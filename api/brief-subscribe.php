<?php
/** brief-subscribe.php — DOUBLE OPT-IN for the Weekly Regional Bite Brief.
 *
 *  Table: weekly_brief_subscribers
 *    (id, email, region, status, consent_text, consent_at, source,
 *     unsubscribe_token, confirm_token, confirm_sent_at, confirmed_at,
 *     unsubscribed_at, created_at, updated_at)
 *
 *  Status is a state machine, and only 'active' is ever mailed:
 *    pending      signed up, waiting for the click in the confirmation email
 *    active       mailbox ownership proven; the brief sender selects these
 *    unsubscribed clicked unsubscribe (or re-signup is pending again)
 *
 *  Why pending exists: a signup form can be filled by anything — scrapers,
 *  form spam, a purchased list — and any address it collects can be mailed to
 *  without the owner ever agreeing. Requiring a click at that address means a
 *  seeded list can only ever produce pending rows that never send, and a
 *  hard-bounced address cannot be un-suppressed by a bot either (the
 *  suppression row is cleared at confirmation, not at signup).
 *
 *  Wording, pages, throttle and schema upgrades are shared with the monthly
 *  list in optin.php.
 *
 *  Actions:
 *    POST action=subscribe   email, region, consent='yes', source?, lang?
 *    GET  action=confirm&token=   (clicked from the email; returns HTML)
 *    GET  action=unsubscribe&token=
 *    GET  action=status&email=
 */

require_once __DIR__ . '/db-config.php';
require_once __DIR__ . '/smtp-relay.php';
require_once __DIR__ . '/optin.php';
require_once __DIR__ . '/pending-sweep.php';
require_once __DIR__ . '/api-i18n.php';

function bOut(bool $ok, $value = null, int $status = 200): void {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    http_response_code($status);
    echo json_encode($ok ? ['ok' => true, 'data' => $value] : ['ok' => false, 'error' => $value], JSON_UNESCAPED_SLASHES);
    exit;
}

function briefTable(PDO $db): void {
    $db->exec("CREATE TABLE IF NOT EXISTS weekly_brief_subscribers (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        email VARCHAR(190) NOT NULL,
        region VARCHAR(40) NOT NULL DEFAULT 'global-fresh',
        status ENUM('pending','active','unsubscribed') NOT NULL DEFAULT 'pending',
        consent_text VARCHAR(255) NOT NULL,
        consent_at DATETIME NOT NULL,
        source VARCHAR(100) NOT NULL DEFAULT 'members-area',
        unsubscribe_token CHAR(64) NOT NULL,
        confirm_token CHAR(64) NULL,
        confirm_sent_at DATETIME NULL,
        confirmed_at DATETIME NULL,
        unsubscribed_at DATETIME NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY uq_brief_email (email),
        UNIQUE KEY uq_brief_token (unsubscribe_token),
        UNIQUE KEY uq_confirm_token (confirm_token),
        KEY ix_brief_region_status (region, status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
}

/* valid regions come from the same file the site matcher uses */
function validRegions(): array {
    $p = dirname(__DIR__, 2) . '/blueseas-fishing-working-website/blueseasfishing.com/assets/data/brief-regions.json';
    foreach ([$p, __DIR__ . '/../assets/data/brief-regions.json'] as $file) {
        if (is_readable($file)) {
            $j = json_decode((string)file_get_contents($file), true);
            if (is_array($j) && !empty($j['regions'])) {
                return array_map(fn($r) => $r['key'] ?? '', $j['regions']);
            }
        }
    }
    return ['europe-east','europe-west','europe-north','europe-south','med','uk-ireland','global-fresh','global-salt'];
}

$action = $_GET['action'] ?? $_POST['action'] ?? 'status';
$siteUrl = 'https://www.blueseasfishing.com';
$path = '/api/brief-subscribe.php';
$lang = apiRequestLang();

try {
    $db = bsfDb();
    briefTable($db);
    optinMigrate($db, 'weekly_brief_subscribers');
    bsfExpirePending($db, 'weekly_brief_subscribers');

    /* ---------------------------------------------------- confirm (click) -- */
    if ($action === 'confirm') {
        $token = trim((string)($_GET['token'] ?? ''));
        $lang = optinLang((string)($_GET['lang'] ?? 'en'));
        $t = optinStrings($lang);
        $ok = false;
        if (preg_match('/^[a-f0-9]{64}$/', $token)) {
            $st = $db->prepare("SELECT id, email FROM weekly_brief_subscribers
                                WHERE confirm_token=?
                                  AND (confirm_sent_at IS NULL OR confirm_sent_at > NOW() - INTERVAL 14 DAY)
                                LIMIT 1");
            $st->execute([$token]);
            if ($row = $st->fetch()) {
                $db->prepare("UPDATE weekly_brief_subscribers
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

    /* ---------------------------------------------------------- subscribe -- */
    if ($action === 'subscribe') {
        // Honeypot: answer as if accepted so a bot cannot tell it failed, but
        // write nothing and mail nothing.
        if (!empty($_POST['website']) || !empty($_POST['hp_name'])) {
            bOut(true, ['status' => 'pending', 'message' => optinStrings($lang)['pending']]);
        }

        $email   = strtolower(trim((string)($_POST['email'] ?? '')));
        $region  = trim((string)($_POST['region'] ?? ''));
        $consent = (string)($_POST['consent'] ?? '');
        $source  = substr(trim((string)($_POST['source'] ?? 'members-area')), 0, 100);
        $lang = optinLang((string)($_POST['lang'] ?? ($_SERVER['HTTP_X_BSF_LANG'] ?? 'en')));
        $t = optinStrings($lang);

        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) bOut(false, apiT('Enter a valid email address.', $lang), 422);
        if ($consent !== 'yes') bOut(false, apiT('Please agree to receive the weekly brief.', $lang), 422);
        if (!in_array($region, validRegions(), true)) bOut(false, apiT('Unknown region.', $lang), 422);

        $st = $db->prepare("SELECT id, status, unsubscribe_token, confirm_token, confirm_sent_at
                            FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $row = $st->fetch();

        if ($row && $row['status'] === 'active') {
            bOut(true, [
                'email' => $email, 'status' => 'active', 'message' => $t['active'],
                'unsubscribe_url' => $path . '?action=unsubscribe&token=' . $row['unsubscribe_token'],
            ]);
        }

        // Re-sending on every submit would turn the form into a mail cannon; a
        // click on the previous link still works, so just report it is on its way.
        if ($row && $row['confirm_sent_at'] && (time() - strtotime((string)$row['confirm_sent_at'])) < 600
            && !empty($row['confirm_token'])) {
            bOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!optinThrottle('brief-mail:' . $email, 4, 3600)) {
            bOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!optinThrottle('ip:' . optinIp(), 12, 3600)) {
            bOut(false, apiT('Too many signups from this connection. Try again later.', $lang), 429);
        }

        /* A suppressed address already rejected our mail. Mailing it a
         * confirmation would only manufacture another bounce, so the row is
         * recorded and left unconfirmed: it can never send, and nothing leaves
         * the server. Same answer as a normal signup, so the form cannot be used
         * to probe which addresses are on the suppression list. */
        $isSuppressed = optinSuppressed($db, $email);

        $confirm = bin2hex(random_bytes(32));
        $consentText = 'Double opt-in: Weekly Regional Bite Brief (' . $region . ')';
        $db->prepare("INSERT INTO weekly_brief_subscribers
                (email, region, status, consent_text, consent_at, source, unsubscribe_token,
                 confirm_token, confirm_sent_at, confirmed_at, unsubscribed_at)
                VALUES (?,?,'pending',?,NOW(),?,?,?,NOW(),NULL,NULL)
                ON DUPLICATE KEY UPDATE region=VALUES(region), status='pending',
                    consent_text=VALUES(consent_text), consent_at=NOW(), source=VALUES(source),
                    confirm_token=VALUES(confirm_token), confirm_sent_at=NOW(),
                    confirmed_at=NULL, unsubscribed_at=NULL")
           ->execute([$email, $region, $consentText, $source, bin2hex(random_bytes(32)), $confirm]);

        $st = $db->prepare("SELECT region, unsubscribe_token FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $saved = $st->fetch() ?: ['region' => $region, 'unsubscribe_token' => ''];

        $confirmUrl = $siteUrl . $path . '?action=confirm&token=' . $confirm . '&lang=' . $lang;
        $unsubUrl = $siteUrl . $path . '?action=unsubscribe&token=' . $saved['unsubscribe_token'] . '&lang=' . $lang;
        $sent = $isSuppressed ? true : optinSendConfirm('brief', $email, $confirmUrl, $unsubUrl, (string)$saved['region'], $lang);

        if (!$sent) {
            // Say so instead of pretending: an unconfirmed address is never mailed.
            bOut(false, apiT('We could not send the confirmation email just now. Please try again in a few minutes.', $lang), 503);
        }

        bOut(true, [
            'email' => $email,
            'region' => $saved['region'],
            'status' => 'pending',
            'message' => $t['pending'],
            'unsubscribe_url' => $path . '?action=unsubscribe&token=' . $saved['unsubscribe_token'],
        ]);
    }

    if ($action === 'unsubscribe') {
        $token = trim((string)($_GET['token'] ?? ''));
        $lang = optinLang((string)($_GET['lang'] ?? 'en'));
        $t = optinStrings($lang);
        if (!preg_match('/^[a-f0-9]{64}$/', $token)) {
            if (($_GET['format'] ?? '') === 'json') bOut(false, apiT('Bad token.', $lang), 422);
            optinPage($lang, $t['badTitle'], '<p>' . htmlspecialchars($t['badBody']) . '</p>');
        }
        $st = $db->prepare("UPDATE weekly_brief_subscribers
                            SET status='unsubscribed', unsubscribed_at=NOW(), confirm_token=NULL
                            WHERE unsubscribe_token=?");
        $st->execute([$token]);
        if (($_GET['format'] ?? '') === 'json') bOut(true, ['unsubscribed' => $st->rowCount() > 0]);
        // A one-click unsubscribe in a mail client must not need JavaScript.
        optinPage($lang, $t['unsubTitle'], '<p>' . htmlspecialchars($t['unsubBody']) . '</p>');
    }

    if ($action === 'status') {
        $email = strtolower(trim((string)($_GET['email'] ?? '')));
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) bOut(false, apiT('Enter a valid email address.', $lang), 422);
        $st = $db->prepare("SELECT email, region, status FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $row = $st->fetch() ?: null;
        bOut(true, $row ?: ['email' => $email, 'region' => null, 'status' => 'none']);
    }

    bOut(false, apiT('Unknown action', $lang), 400);
} catch (Throwable $e) {
    error_log('Blue Seas brief-subscribe failure: ' . $e->getMessage());
    bOut(false, apiT('Service temporarily unavailable', $lang), 500);
}
