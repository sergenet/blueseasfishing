<?php
/**
 * newsletter-cron.php — scheduled sender for the monthly "bite brief".
 *
 * Called monthly by the local scheduled task (run-monthly.ps1) after the
 * content pipeline has deployed. Behavior:
 *   GET  ?key=CRON_KEY           -> status snapshot (subscribers by state,
 *                                   last issue sent, pending issue).
 *   POST ?key=CRON_KEY           -> send the pending month's issue:
 *                                   - personalized per subscriber.state_slug
 *                                     (newsletter-issues/<stamp>/<state>.html)
 *                                   - national fallback for NULL/unknown state
 *                                   - logs the send per month; refuses to
 *                                     re-send a month already logged.
 *
 * The CRON_KEY lives in the Node app .env (CRON_KEY=...). Never committed.
 * Delivery priority: authenticated Namecheap SMTP relay (SMTP_* in .env) →
 * SendGrid HTTP API if SENDGRID_API_KEY set → server mail() as last resort.
 */

require_once __DIR__ . '/db-config.php';
require_once __DIR__ . '/smtp-relay.php';
require_once __DIR__ . '/pending-sweep.php';

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function out(bool $ok, $value = null, int $status = 200): void {
    http_response_code($status);
    echo json_encode($ok ? ['ok' => true, 'data' => $value] : ['ok' => false, 'error' => $value], JSON_UNESCAPED_SLASHES);
    exit;
}

/* ------------------------------------------------------------- config -- */
/* Secrets live in the Node app's .env (single source of truth, same pattern
 * as premium-token.php). getenv() is the fallback for other environments. */
function bsfEnv(string $name): string {
    static $env = null;
    if ($env === null) {
        $env = [];
        $envFile = '/home/sergbcqk/api/.env';
        if (is_readable($envFile)) {
            foreach (file($envFile, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) as $line) {
                if (preg_match('/^([A-Z0-9_]+)\s*=\s*"?([^"\r\n]*)"?/', $line, $m)) $env[$m[1]] = trim($m[2]);
            }
        }
    }
    return $env[$name] ?? (getenv($name) ?: '');
}

$key = $_GET['key'] ?? '';
$expected = bsfEnv('CRON_KEY');
if (!$expected || !hash_equals($expected, $key)) out(false, 'Forbidden', 403);

$siteUrl = 'https://www.blueseasfishing.com';
$issuesRoot = __DIR__ . '/../newsletter-issues'; // monthly bundles uploaded next to the web root
$fromEmail = bsfEnv('NEWSLETTER_FROM') ?: 'contact@blueseasfishing.com'; // real mailbox = replies land somewhere
$fromName = 'Blue Seas Fishing';
$sendgridKey = bsfEnv('SENDGRID_API_KEY');
// Relay first (authenticated Namecheap SMTP), then SendGrid if keyed, else
// anonymous server mail() — SPF still authorizes this host as last resort.
$sendMode = bsfSmtpReady() ? 'smtp' : ($sendgridKey ? 'sendgrid' : 'mail');
$batchSize = (int)(bsfEnv('NEWSLETTER_BATCH') ?: 50); // throttled batch to stay well under cPanel 200/hr limit

/* --------------------------------------------------------------- db ---- */
try {
    $db = bsfDb();
} catch (Throwable $e) {
    error_log('newsletter-cron db fail: ' . $e->getMessage());
    out(false, 'Database unavailable.', 500);
}
$db->exec("CREATE TABLE IF NOT EXISTS newsletter_send_log (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    stamp VARCHAR(7) NOT NULL,
    issue VARCHAR(100) NOT NULL,
    recipients INT UNSIGNED NOT NULL DEFAULT 0,
    last_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
    sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_send (stamp, issue)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

/* Hard-bounce suppression. A mailbox that rejected one issue will reject the
 * next one too, and mailing it repeatedly is what teaches Gmail/Yahoo that this
 * sender ignores its own bounces. Rows here are permanent and only stop sends:
 * the subscriber record itself is untouched, so history and a later explicit
 * re-subscribe both survive. */
bsfEnsureSuppressions($db); // shared with the weekly brief sender

/* add state column if the table predates personalization */
$col = $db->query("SHOW COLUMNS FROM newsletter_subscribers LIKE 'state_slug'")->fetch();
if (!$col) {
    $db->exec("ALTER TABLE newsletter_subscribers ADD COLUMN state_slug VARCHAR(40) NULL AFTER source,
               ADD INDEX ix_state_slug (state_slug)");
}
/* send-log: add the resumable cursor and the failure tally if the table
 * predates them (shared with admin.php, in db-config.php) */
bsfEnsureSendLogColumns($db);

/* Every scheduled tick retires unconfirmed signups whose link has expired, so
 * the pending count keeps meaning "people mid-flow" and the health check's wave
 * alert does not drown in months of abandoned rows. Cheap, idempotent, harmless
 * on a table with no pending rows. */
try {
    bsfExpirePending($db, 'newsletter_subscribers');
} catch (Throwable $e) {
    error_log('newsletter-cron pending sweep: ' . $e->getMessage());
}
/* Keep the retirement log a year deep: the report reads 30 days and the
 * watchdog 7, so older aggregate rows are only storage. Ticks are the right
 * place for housekeeping; a signup submit is not. */
bsfPruneSweepLog($db);

/* ------------------------------------------------------------ helpers -- */
function monthStamp(int $back = 0): string {
    $t = (new DateTime('first day of this month'))->modify("-{$back} months");
    return $t->format('Y-m');
}

function issuePath(string $issuesRoot, string $stamp, string $issue): ?string {
    $p = rtrim($issuesRoot, '/') . '/' . $stamp . '/' . $issue . '.html';
    return is_file($p) ? $p : null;
}

/** CAN-SPAM postal address, appended to every outbound email whatever the
 *  transport. Previously only sendViaMail() added it, so switching to SendGrid
 *  (or adding it later) would have silently dropped the required address. */
function bsfPostalFooter(string $html): string {
    $postal = trim(bsfEnv('NEWSLETTER_POSTAL'));
    if ($postal === '') return $html;
    $line = '<div style="color:#94a3b8;font-size:11px;margin-top:10px">' . htmlspecialchars($postal, ENT_QUOTES, 'UTF-8') . '</div>';
    if (strpos($html, '</body>') !== false) return str_replace('</body>', $line . '</body>', $html);
    return $html . $line;
}

function sendViaSendgrid(string $apiKey, string $toEmail, string $subject, string $html, string $fromEmail, string $fromName): array {
    $html = bsfPostalFooter($html);
    $payload = [
        'personalizations' => [[ 'to' => [['email' => $toEmail]] ]],
        'from' => ['email' => $fromEmail, 'name' => $fromName],
        'subject' => $subject,
        'content' => [
            ['type' => 'text/plain', 'value' => buildTextVersion($html)],
            ['type' => 'text/html', 'value' => $html],
        ],
        'categories' => ['bite-brief'],
    ];
    $group = (int)(bsfEnv('SENDGRID_UNSUB_GROUP') ?: 0);
    if ($group > 0) $payload['asm'] = ['group_id' => $group];
    $ch = curl_init('https://api.sendgrid.com/v3/mail/send');
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $apiKey, 'Content-Type: application/json'],
        CURLOPT_POSTFIELDS => json_encode($payload),
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HEADER => true,
        CURLOPT_TIMEOUT => 20,
    ]);
    $resp = curl_exec($ch);
    $status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    $err = curl_error($ch);
    curl_close($ch);
    if ($resp === false) return [0, 'curl: ' . $err];
    return [$status, ''];
}

/** Local MTA fallback: the domain's SPF record authorizes the web server IPs
 *  (66.29.153.5/6 via spf.web-hosting.com), so PHP mail() from this host is
 *  SPF-aligned. Lower deliverability than SendGrid (no dedicated DKIM signing
 *  feedback), but it means the first sends can go out with zero setup. Used
 *  automatically when SENDGRID_API_KEY is absent. */
/** Plain-text alternative derived from the issue HTML — spam filters trust
 *  multipart/alternative far more than bare HTML from a new sender. */
function buildTextVersion(string $html): string {
    $t = preg_replace('/<br\s*\/?>/i', "\n", $html);
    $t = preg_replace('/<\/(p|div|tr|h[1-6]|li)>/i', "\n", $t);
    $t = preg_replace_callback('/<a[^>]*href="([^"]*)"[^>]*>(.*?)<\/a>/is', function ($m) {
        $text = trim(preg_replace('/\s+/', ' ', strip_tags($m[2])));
        return $text . ' <' . $m[1] . '>';
    }, $t);
    $t = strip_tags($t);
    $t = html_entity_decode($t, ENT_QUOTES | ENT_HTML5, 'UTF-8');
    $t = preg_replace('/[ \t]+/', ' ', $t);
    $t = preg_replace('/\n{3,}/', "\n\n", $t);
    return trim($t);
}

function sendViaMail(string $toEmail, string $subject, string $html, string $fromEmail, string $fromName, string $unsubUrl = ''): array {
    $html = bsfPostalFooter($html);
    $text = buildTextVersion($html);
    $boundary = 'bsf_' . bin2hex(random_bytes(12));
    $headers = [
        'MIME-Version: 1.0',
        'From: ' . $fromName . ' <' . $fromEmail . '>',
        'Reply-To: ' . $fromEmail,
        'X-Mailer: BSF-bite-brief',
    ];
    if ($unsubUrl !== '') $headers[] = 'List-Unsubscribe: <' . $unsubUrl . '>';
    $headers[] = 'Content-Type: multipart/alternative; boundary="' . $boundary . '"';
    // quoted-printable (RFC 2045) keeps every transport line <=76 chars via
    // soft breaks. Raw 8bit HTML can contain a single multi-thousand-char line,
    // which strict receivers permanently reject (Yahoo: "lines too long",
    // 4096 limit) — decode() returns the exact original bytes, so rendering
    // is unchanged.
    $body = "--$boundary\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n" . quoted_printable_encode($text) . "\r\n--$boundary\r\nContent-Type: text/html; charset=UTF-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n" . quoted_printable_encode($html) . "\r\n--$boundary--";
    $encSubject = '=?UTF-8?B?' . base64_encode($subject) . '?=';
    if (bsfSmtpReady()) {
        // Authenticated relay; on failure fall back to server mail() so a
        // transient SMTP error never silently drops a subscriber's copy.
        [$code, $err] = bsfSmtpSend($toEmail, $subject, implode("\r\n", $headers), $body);
        if ($code >= 200 && $code < 300) { bsfTransport('smtp'); return [$code, '']; }
        error_log("BSF SMTP relay failed for $toEmail ($err) — falling back to mail()");
        bsfTransport('smtp-fallback-mail');
    } else {
        bsfTransport('mail');
    }
    $ok = @mail($toEmail, $encSubject, $body, implode("\r\n", $headers));
    return $ok ? [250, ''] : [0, 'mail() returned false'];
}

/* ------------------------------------------------------------- status -- */
/* Test mode: GET &mode=test&email=you@example.com[&state=texas]
 * Sends the CURRENT month's issue (state or national) to one address.
 * Never touches the send log, the subscriber table, or the lead history —
 * a pure preview so the owner can see exactly what subscribers receive. */
if ($_SERVER['REQUEST_METHOD'] === 'GET' && ($_GET['mode'] ?? '') === 'test') {
    $stamp = monthStamp();
    $to = trim($_GET['email'] ?? '');
    if (!filter_var($to, FILTER_VALIDATE_EMAIL)) out(false, 'Valid &email= required.', 422);
    $state = preg_replace('/[^a-z-]/', '', strtolower($_GET['state'] ?? ''));
    $issue = $state !== '' && issuePath($issuesRoot, $stamp, $state) ? $state : 'national';
    $html = (string)file_get_contents(issuePath($issuesRoot, $stamp, $issue));
    $html = str_replace('{{UNSUB_TOKEN}}', 'test-preview', $html);
    $sf = $issuesRoot . '/' . $stamp . '/' . $issue . '.subject.txt';
    $testSubject = (is_file($sf) ? trim((string)file_get_contents($sf)) : "What's biting this month") . ' [TEST]';
    if ($sendMode === 'sendgrid') {
        [$status, $err] = sendViaSendgrid($sendgridKey, $to, $testSubject, $html, $fromEmail, $fromName);
    } else {
        [$status, $err] = sendViaMail($to, $testSubject, $html, $fromEmail, $fromName,
            $siteUrl . '/api/newsletter.php?unsubscribe=test-preview');
    }
    out($status >= 200 && $status < 300, [
        'mode' => $sendMode, 'transport' => bsfTransport() ?: $sendMode,
        'issue' => $issue, 'subject' => $testSubject,
        'http_status' => $status, 'error' => $err ?: null,
        'note' => 'Preview only - not logged, subscribers unaffected.',
    ]);
}

if ($_SERVER['REQUEST_METHOD'] === 'GET') {
    $byState = $db->query("SELECT COALESCE(NULLIF(state_slug,''),'(none)') s, COUNT(*) n
                           FROM newsletter_subscribers WHERE status='active' GROUP BY s ORDER BY n DESC")->fetchAll();
    /* failed / unreached are what tell a finished issue from an abandoned one:
     * the watchdog reads the newest row to spot a send that stopped part-way. */
    $log = $db->query("SELECT stamp, issue, recipients, failed, unreached, sent_at
                       FROM newsletter_send_log ORDER BY sent_at DESC LIMIT 6")->fetchAll();
    $stamp = monthStamp();
    $hasIssues = is_dir($issuesRoot . '/' . $stamp);
    out(true, [
        'subscribers' => $db->query("SELECT COUNT(*) FROM newsletter_subscribers WHERE status='active'")->fetchColumn(),
        'by_state' => $byState,
        'pending_stamp' => $stamp,
        'issues_uploaded' => $hasIssues,
        'recent_sends' => $log,
        'last_send' => $log[0] ?? null,
        'suppressed' => (int)$db->query("SELECT COUNT(*) FROM newsletter_suppressions")->fetchColumn(),
        /* Signups waiting for their confirmation click. They are never mailed, but
         * a sudden jump is the only visible trace of a bot filling the form. */
        'pending' => (int)$db->query("SELECT COUNT(*) FROM newsletter_subscribers WHERE status='pending'")->fetchColumn(),
        'pending_oldest_days' => ($p = $db->query("SELECT DATEDIFF(NOW(), MIN(confirm_sent_at))
            FROM newsletter_subscribers WHERE status='pending'")->fetchColumn()) === null ? null : (int)$p,
        /* Unconfirmed signups the sweep has retired in the last 30 days: the other
         * half of the list-health story, reported alongside the live pending count.
         * 7 days is what the weekly watchdog compares run to run. */
        'retired_30d' => bsfRetiredRecently($db, 'newsletter_subscribers'),
        'retired_7d' => bsfRetiredRecently($db, 'newsletter_subscribers', 7),
        /* Per-day tallies (only days with retirements) so the weekly check can
         * draw the shape in an email; aggregates, never addresses. */
        'retired_daily_30d' => bsfRetiredDaily($db, 'newsletter_subscribers'),
        /* active minus suppressed = what the next issue will actually reach */
        'sendable' => (int)$db->query("SELECT COUNT(*) FROM newsletter_subscribers s
            WHERE s.status='active'
              AND NOT EXISTS (SELECT 1 FROM newsletter_suppressions x WHERE x.email = s.email)")->fetchColumn(),
        'send_mode' => $sendMode,
        'from' => $fromEmail,
        'batch_size' => $batchSize,
    ]);
}

/* ---------------------------------------------------------- suppress -- */
/* POST ?key=CRON_KEY&action=suppress with form field `emails` (newline-,
 * space- or comma-separated) and optional `note`. Duplicates are ignored, so
 * re-posting a harvested list is always safe. */
if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_GET['action'] ?? '') === 'suppress') {
    $raw = (string)($_POST['emails'] ?? '');
    if (trim($raw) === '') out(false, 'No addresses supplied (form field "emails").', 422);
    $tokens = preg_split('/[\s,;]+/', $raw, -1, PREG_SPLIT_NO_EMPTY);
    if (count($tokens) > 5000) out(false, 'Too many addresses in one call (max 5000).', 422);
    $note = substr(trim((string)($_POST['note'] ?? '')), 0, 255);
    $ins = $db->prepare("INSERT IGNORE INTO newsletter_suppressions (email, reason, note) VALUES (?, 'hard_bounce', ?)");
    $added = 0; $dupe = 0; $invalid = [];
    foreach ($tokens as $t) {
        $e = strtolower(trim($t));
        if (!filter_var($e, FILTER_VALIDATE_EMAIL)) {
            if (count($invalid) < 20) $invalid[] = $t;
            continue;
        }
        $ins->execute([$e, $note !== '' ? $note : 'hard bounce']);
        if ($ins->rowCount() === 1) $added++; else $dupe++;
    }
    out(true, [
        'added' => $added,
        'already_suppressed' => $dupe,
        'invalid' => $invalid,
        'invalid_count' => count($invalid),
        'suppressed_total' => (int)$db->query("SELECT COUNT(*) FROM newsletter_suppressions")->fetchColumn(),
    ]);
}

/* POST ?key=CRON_KEY&action=unsuppress with form field `emails` removes
 * suppressions again. Needed for addresses that were suppressed on weak
 * evidence (a notice that never distinguished a temporary deferral from a dead
 * mailbox): a subscriber who should still be receiving the issue must not be
 * quietly dropped forever. */
if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_GET['action'] ?? '') === 'unsuppress') {
    $raw = (string)($_POST['emails'] ?? '');
    if (trim($raw) === '') out(false, 'No addresses supplied (form field "emails").', 422);
    $tokens = preg_split('/[\s,;]+/', $raw, -1, PREG_SPLIT_NO_EMPTY);
    if (count($tokens) > 5000) out(false, 'Too many addresses in one call (max 5000).', 422);
    $del = $db->prepare("DELETE FROM newsletter_suppressions WHERE email = ?");
    $removed = 0;
    foreach ($tokens as $t) {
        $e = strtolower(trim($t));
        if (!filter_var($e, FILTER_VALIDATE_EMAIL)) continue;
        $del->execute([$e]);
        if ($del->rowCount() > 0) $removed++;
    }
    out(true, [
        'removed' => $removed,
        'suppressed_total' => (int)$db->query("SELECT COUNT(*) FROM newsletter_suppressions")->fetchColumn(),
    ]);
}

/* -------------------------------------------------------------- send -- */
if ($_SERVER['REQUEST_METHOD'] !== 'POST') out(false, 'Method not allowed.', 405);

$stamp = monthStamp();
if (issuePath($issuesRoot, $stamp, 'national') === null) {
    out(false, "Issues for {$stamp} not uploaded yet. Run the monthly pipeline and upload newsletter-issues/{$stamp}/ first.", 409);
}

// Resumable send: (stamp,'monthly') row tracks how far we got. A cron re-run
// continues after last_id instead of re-sending the same batch.
$cur = $db->prepare("SELECT recipients, last_id FROM newsletter_send_log WHERE stamp=? AND issue='monthly'");
$cur->execute([$stamp]);
$cursor = $cur->fetch() ?: ['recipients' => 0, 'last_id' => 0];

$stmt = $db->prepare("SELECT s.id, s.email, COALESCE(NULLIF(s.state_slug,''),'') AS state_slug, s.unsubscribe_token
                      FROM newsletter_subscribers s
                      WHERE s.status='active' AND s.id > ?
                        AND NOT EXISTS (SELECT 1 FROM newsletter_suppressions x WHERE x.email = s.email)
                      ORDER BY s.id ASC LIMIT ?");
$stmt->bindValue(1, (int)$cursor['last_id'], PDO::PARAM_INT);
$stmt->bindValue(2, $batchSize, PDO::PARAM_INT);
$stmt->execute();
$recipients = $stmt->fetchAll();
if (!$recipients) {
    $msg = $cursor['recipients'] > 0
        ? "Issue for {$stamp} complete: {$cursor['recipients']} recipients total."
        : 'No active subscribers; nothing to send.';
    /* Nothing sendable remains past the cursor, so an earlier shortfall is
     * settled: the leftovers unsubscribed or were suppressed instead of waiting.
     * Clearing it keeps the watchdog from reporting a gap that no longer exists. */
    if ($cursor['recipients'] > 0) {
        try {
            $db->prepare("UPDATE newsletter_send_log SET unreached=0 WHERE stamp=? AND issue='monthly'")
               ->execute([$stamp]);
        } catch (Throwable $e) {
            /* column not created yet — nothing to clear */
        }
    }
    out(true, ['message' => $msg, 'sent' => 0, 'complete' => true]);
}

// Subject line from the national issue's subject file.
$subject = "What's biting this month — " . (new DateTime())->format('F Y');
$subjFile = $issuesRoot . '/' . $stamp . '/national.subject.txt';
if (is_file($subjFile)) $subject = trim((string)file_get_contents($subjFile));

try {
$sent = 0; $failed = 0; $errors = []; $maxId = (int)$cursor['last_id'];
foreach ($recipients as $r) {
    $issue = $r['state_slug'] !== '' && issuePath($issuesRoot, $stamp, $r['state_slug']) ? $r['state_slug'] : 'national';
    $html = (string)file_get_contents(issuePath($issuesRoot, $stamp, $issue));
    // personal per-recipient unsubscribe link
    $html = str_replace('{{UNSUB_TOKEN}}', $r['unsubscribe_token'], $html);
    if (!isset($stateSubjects[$issue])) {
        $sf = $issuesRoot . '/' . $stamp . '/' . $issue . '.subject.txt';
        $stateSubjects[$issue] = is_file($sf) ? trim((string)file_get_contents($sf)) : $subject;
    }
    $unsubUrl = $siteUrl . '/api/newsletter.php?unsubscribe=' . $r['unsubscribe_token'];
    if ($sendMode === 'sendgrid') {
        [$status, $err] = sendViaSendgrid($sendgridKey, $r['email'], $stateSubjects[$issue], $html, $fromEmail, $fromName);
    } else {
        [$status, $err] = sendViaMail($r['email'], $stateSubjects[$issue], $html, $fromEmail, $fromName, $unsubUrl);
    }
    if ($status >= 200 && $status < 300) $sent++;
    else { $failed++; if (count($errors) < 5) $errors[] = $r['email'] . ': HTTP ' . $status . ($err ? " {$err}" : ''); }
    $maxId = (int)$r['id'];

    // Gentle 0.5s pause between emails so outgoing mail server is not flooded
    usleep(500000);
}

/* recipients accumulates what was accepted (it is the delivered count the
 * dashboard and reports read); failed accumulates the rest, so an issue's
 * history survives after the batch response is gone. `unreached` is measured
 * after the batch: sendable rows still past the cursor, i.e. addresses this
 * issue has not attempted yet. It is overwritten each batch rather than summed,
 * so the row reads 0 only once the whole list has been covered - a send that
 * stops part-way keeps the shortfall visible in the history. */
$left = (int)$db->query("SELECT COUNT(*) FROM newsletter_subscribers s
    WHERE s.status='active' AND s.id > {$maxId}
      AND NOT EXISTS (SELECT 1 FROM newsletter_suppressions x WHERE x.email = s.email)")->fetchColumn();

$up = $db->prepare("INSERT INTO newsletter_send_log (stamp, issue, recipients, failed, last_id, unreached)
    VALUES (?,'monthly',?,?,?,?)
    ON DUPLICATE KEY UPDATE recipients = recipients + VALUES(recipients),
        failed = failed + VALUES(failed), last_id = VALUES(last_id),
        unreached = VALUES(unreached)");
$up->execute([$stamp, $sent, $failed, $maxId, $left]);
} catch (Throwable $e) {
    error_log('Blue Seas newsletter send failure: ' . $e->getMessage());
    out(false, 'Send failed: ' . $e->getMessage(), 500);
}

out(true, [
    'stamp' => $stamp, 'sent' => $sent, 'failed' => $failed, 'complete' => $left === 0,
    'remaining' => $left,
    'errors' => $errors,
]);
