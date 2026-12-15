<?php
/** newsletter.php — DOUBLE OPT-IN for the monthly Blue Seas Fishing issue.
 *
 *  Table: newsletter_subscribers
 *    (id, email, status, state_slug, consent_text, consent_at, source,
 *     unsubscribe_token, confirm_token, confirm_sent_at, confirmed_at,
 *     unsubscribed_at, created_at, updated_at)
 *
 *  Same three states as the weekly brief, and the same rule: only 'active' is
 *  ever selected by the monthly sender, so an address that nobody can prove
 *  they own never receives the issue. Filling in the form writes 'pending' and
 *  mails one confirmation link; the click in that mailbox is what activates it.
 *
 *  Existing active rows are left alone — this upgrade must not silently
 *  unsubscribe the people who already confirmed by being on the list.
 *
 *  Actions:
 *    POST                          email, state?, consent='yes', source?, lang?
 *    GET  ?confirm=token&lang=     (clicked from the email; returns HTML)
 *    GET  ?unsubscribe=token       (email footer; HTML, or &format=json)
 *    GET  ?check=email             (status probe used by the subscribe page)
 */

require_once __DIR__ . '/db-config.php';
require_once __DIR__ . '/smtp-relay.php';
require_once __DIR__ . '/optin.php';
require_once __DIR__ . '/pending-sweep.php';
require_once __DIR__ . '/api-i18n.php';

header('Cache-Control: no-store');
$lang = apiRequestLang();

function newsletterOut(bool $ok, $value = null, int $status = 200): void {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code($status);
    echo json_encode($ok ? ['ok' => true, 'data' => $value] : ['ok' => false, 'error' => $value], JSON_UNESCAPED_SLASHES);
    exit;
}

function newsletterTable(PDO $db): void {
    $db->exec("CREATE TABLE IF NOT EXISTS newsletter_subscribers (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        email VARCHAR(190) NOT NULL,
        status ENUM('pending','active','unsubscribed') NOT NULL DEFAULT 'pending',
        consent_text VARCHAR(255) NOT NULL,
        consent_at DATETIME NOT NULL,
        source VARCHAR(100) NOT NULL DEFAULT 'homepage',
        unsubscribe_token CHAR(64) NOT NULL,
        confirm_token CHAR(64) NULL,
        confirm_sent_at DATETIME NULL,
        confirmed_at DATETIME NULL,
        unsubscribed_at DATETIME NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY uq_newsletter_email (email),
        UNIQUE KEY uq_newsletter_token (unsubscribe_token),
        UNIQUE KEY uq_confirm_token (confirm_token)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
}

$siteUrl = 'https://www.blueseasfishing.com';
$path = '/api/newsletter.php';

try {
    $db = bsfDb();
    newsletterTable($db);
    optinMigrate($db, 'newsletter_subscribers');
    bsfExpirePending($db, 'newsletter_subscribers');

    /* ---------------------------------------------------- confirm (click) -- */
    $confirmToken = (string)($_GET['confirm'] ?? (($_GET['action'] ?? '') === 'confirm' ? ($_GET['token'] ?? '') : ''));
    if ($confirmToken !== '') {
        $lang = optinLang((string)($_GET['lang'] ?? 'en'));
        $t = optinStrings($lang);
        $ok = false;
        if (preg_match('/^[a-f0-9]{64}$/', $confirmToken)) {
            $st = $db->prepare("SELECT id, email FROM newsletter_subscribers
                                WHERE confirm_token=?
                                  AND (confirm_sent_at IS NULL OR confirm_sent_at > NOW() - INTERVAL 14 DAY)
                                LIMIT 1");
            $st->execute([$confirmToken]);
            if ($row = $st->fetch()) {
                $db->prepare("UPDATE newsletter_subscribers
                              SET status='active', confirmed_at=NOW(), confirm_token=NULL, unsubscribed_at=NULL
                              WHERE id=?")->execute([$row['id']]);
                optinClearSuppression($db, $row['email']);
                $ok = true;
            }
        }
        if ($ok) {
            optinPage($lang, $t['doneTitle'], '<p>' . htmlspecialchars($t['doneBody']) . '</p>'
                . '<p><a class="btn" href="' . $siteUrl . '/subscribe.html">' . htmlspecialchars($t['back']) . '</a></p>');
        }
        optinPage($lang, $t['badTitle'], '<p>' . htmlspecialchars($t['badBody']) . '</p>'
            . '<p><a class="btn" href="' . $siteUrl . '/subscribe.html">' . htmlspecialchars($t['back']) . '</a></p>');
    }

    if ($_SERVER['REQUEST_METHOD'] === 'POST') {
        // Honeypot: a spambot gets the same answer as a real signup, but nothing
        // is written and nothing is mailed.
        if (!empty($_POST['website']) || !empty($_POST['hp_name'])) {
            newsletterOut(true, ['status' => 'pending', 'message' => optinStrings($lang)['pending']]);
        }

        $email = strtolower(trim((string)($_POST['email'] ?? '')));
        $consent = (string)($_POST['consent'] ?? '');
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) newsletterOut(false, apiT('Enter a valid email address.', $lang), 422);
        if ($consent !== 'yes') newsletterOut(false, apiT('Please agree to receive the newsletter.', $lang), 422);

        $source = substr(preg_replace('/[^a-zA-Z0-9_.-]/', '', (string)($_POST['source'] ?? 'homepage')), 0, 100) ?: 'homepage';
        // Optional state for the personalized monthly issue (slug, e.g. "texas").
        $state = strtolower(trim((string)($_POST['state'] ?? '')));
        if ($state !== '' && !preg_match('/^[a-z][a-z-]{1,39}$/', $state)) $state = '';
        $lang = optinLang((string)($_POST['lang'] ?? ($_SERVER['HTTP_X_BSF_LANG'] ?? 'en')));
        $t = optinStrings($lang);

        $st = $db->prepare("SELECT id, status, state_slug, unsubscribe_token, confirm_token, confirm_sent_at
                            FROM newsletter_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $row = $st->fetch();

        if ($row && $row['status'] === 'active') {
            // Already confirmed: keep them subscribed, just honour a new state
            // choice. Never bounce them back to pending.
            if ($state !== '' && $state !== (string)$row['state_slug']) {
                $db->prepare("UPDATE newsletter_subscribers SET state_slug=? WHERE id=?")->execute([$state, $row['id']]);
            }
            newsletterOut(true, [
                'email' => $email,
                'status' => 'active',
                'message' => $t['active'] . ($state !== '' ? ' ' . str_replace('{state}', $state, apiT('Your monthly issue is personalised to {state}.', $lang)) : ''),
                'unsubscribe_url' => $path . '?unsubscribe=' . $row['unsubscribe_token'],
            ]);
        }

        // One confirmation per ten minutes per address; a click on the previous
        // link still works, so repeated submits need no new mail.
        if ($row && $row['confirm_sent_at'] && (time() - strtotime((string)$row['confirm_sent_at'])) < 600
            && !empty($row['confirm_token'])) {
            newsletterOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!optinThrottle('monthly-mail:' . $email, 4, 3600)) {
            newsletterOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!optinThrottle('ip:' . optinIp(), 12, 3600)) {
            newsletterOut(false, apiT('Too many signups from this connection. Try again later.', $lang), 429);
        }

        /* Suppressed address: record the pending row but never mail it — a
         * confirmation to a dead mailbox is just another bounce. Identical
         * response, so the form cannot be used to test who is suppressed. */
        $isSuppressed = optinSuppressed($db, $email);

        $confirm = bin2hex(random_bytes(32));
        $consentText = 'Double opt-in: monthly Blue Seas Fishing newsletter'
            . ($state !== '' ? ' (' . $state . ')' : '');
        $db->prepare("INSERT INTO newsletter_subscribers
                (email, status, consent_text, consent_at, source, state_slug, unsubscribe_token,
                 confirm_token, confirm_sent_at, confirmed_at, unsubscribed_at)
                VALUES (?,'pending',?,NOW(),?,?,?,?,NOW(),NULL,NULL)
                ON DUPLICATE KEY UPDATE status='pending', consent_text=VALUES(consent_text),
                    consent_at=NOW(), source=VALUES(source),
                    state_slug=COALESCE(NULLIF(VALUES(state_slug),''),state_slug),
                    confirm_token=VALUES(confirm_token), confirm_sent_at=NOW(),
                    confirmed_at=NULL, unsubscribed_at=NULL")
           ->execute([$email, $consentText, $source, $state, bin2hex(random_bytes(32)), $confirm]);

        $st = $db->prepare("SELECT state_slug, unsubscribe_token FROM newsletter_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $saved = $st->fetch() ?: ['state_slug' => $state, 'unsubscribe_token' => ''];

        $confirmUrl = $siteUrl . $path . '?confirm=' . $confirm . '&lang=' . $lang;
        // A human clicks this in their mail client, so it lands on the page, not
        // on JSON (format=json stays available for scripts).
        $unsubUrl = $siteUrl . $path . '?unsubscribe=' . $saved['unsubscribe_token'] . '&lang=' . $lang;
        $context = (string)$saved['state_slug'] !== '' ? ucfirst((string)$saved['state_slug']) . ' edition' : '';
        $sent = $isSuppressed ? true : optinSendConfirm('monthly', $email, $confirmUrl, $unsubUrl, $context, $lang);

        if (!$sent) {
            newsletterOut(false, apiT('We could not send the confirmation email just now. Please try again in a few minutes.', $lang), 503);
        }

        newsletterOut(true, [
            'email' => $email,
            'status' => 'pending',
            'message' => $t['pending'],
            'unsubscribe_url' => $path . '?unsubscribe=' . $saved['unsubscribe_token'],
        ]);
    }

    if ($_SERVER['REQUEST_METHOD'] === 'GET' && isset($_GET['unsubscribe'])) {
        $token = trim((string)$_GET['unsubscribe']);
        $lang = optinLang((string)($_GET['lang'] ?? 'en'));
        $t = optinStrings($lang);
        if (!preg_match('/^[a-f0-9]{64}$/', $token)) {
            if (($_GET['format'] ?? '') === 'json') newsletterOut(false, apiT('Invalid unsubscribe link.', $lang), 400);
            optinPage($lang, $t['badTitle'], '<p>' . htmlspecialchars($t['badBody']) . '</p>');
        }
        $stmt = $db->prepare("UPDATE newsletter_subscribers
                              SET status='unsubscribed', unsubscribed_at=NOW(), confirm_token=NULL
                              WHERE unsubscribe_token=?");
        $stmt->execute([$token]);
        if (($_GET['format'] ?? '') === 'json') {
            newsletterOut(true, ['message' => apiT('You have been unsubscribed.', $lang), 'unsubscribed' => $stmt->rowCount() > 0]);
        }
        optinPage($lang, $t['unsubTitle'], '<p>' . htmlspecialchars($t['unsubBody']) . '</p>');
    }

    /* Read-only status probe for the subscribe page's "You are subscribed"
     * state (returns a value only for an exact address the caller knows). */
    if ($_SERVER['REQUEST_METHOD'] === 'GET' && isset($_GET['check'])) {
        $email = strtolower(trim((string)$_GET['check']));
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) newsletterOut(false, apiT('Invalid email.', $lang), 422);
        $stmt = $db->prepare("SELECT status FROM newsletter_subscribers WHERE email=? LIMIT 1");
        $stmt->execute([$email]);
        $row = $stmt->fetch();
        newsletterOut(true, ['email' => $email, 'status' => $row['status'] ?? 'none']);
    }

    newsletterOut(false, apiT('Method not allowed.', $lang), 405);
} catch (Throwable $e) {
    error_log('Blue Seas newsletter failure: ' . $e->getMessage());
    newsletterOut(false, apiT('Subscription service temporarily unavailable.', $lang), 500);
}
