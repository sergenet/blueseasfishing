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
 *  Actions:
 *    POST action=subscribe   email, region, consent='yes', source?, lang?
 *    GET  action=confirm&token=   (clicked from the email; returns HTML)
 *    GET  action=unsubscribe&token=
 *    GET  action=status&email=
 */

require_once __DIR__ . '/db-config.php';
require_once __DIR__ . '/smtp-relay.php';

/* smtp-relay.php expects bsfEnv(); newsletter-cron.php normally provides it.
 * Same .env, same resolution order, so both endpoints read one set of secrets. */
if (!function_exists('bsfEnv')) {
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
}

function bOut(bool $ok, $value = null, int $status = 200): void {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    http_response_code($status);
    echo json_encode($ok ? ['ok' => true, 'data' => $value] : ['ok' => false, 'error' => $value], JSON_UNESCAPED_SLASHES);
    exit;
}

/** One page of plain HTML for the confirm/unsubscribe clicks. */
function bPage(string $lang, string $title, string $body): void {
    $dir = in_array($lang, ['ar', 'he', 'fa'], true) ? 'rtl' : 'ltr';
    header('Content-Type: text/html; charset=utf-8');
    header('Cache-Control: no-store');
    echo '<!DOCTYPE html><html lang="' . htmlspecialchars($lang) . '" dir="' . $dir . '"><head>'
        . '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        . '<meta name="robots" content="noindex">'
        . '<title>' . htmlspecialchars($title) . '</title>'
        . '<style>body{margin:0;background:#f4f7fa;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1a365d}'
        . '.card{max-width:560px;margin:12vh auto;background:#fff;border-radius:14px;padding:32px 28px;'
        . 'box-shadow:0 10px 30px rgba(16,42,79,.12)}h1{font-size:22px;margin:0 0 12px}'
        . 'a.btn{display:inline-block;margin-top:18px;background:#1a365d;color:#fff;text-decoration:none;'
        . 'padding:11px 20px;border-radius:8px;font-weight:600}p{margin:0 0 10px}</style></head><body>'
        . '<main class="card"><h1>' . htmlspecialchars($title) . '</h1>' . $body . '</main></body></html>';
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
        UNIQUE KEY uq_brief_confirm (confirm_token),
        KEY ix_brief_region_status (region, status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
}

/** Upgrade a table created before double opt-in, in place, once. */
function briefMigrate(PDO $db): void {
    $col = $db->query("SHOW COLUMNS FROM weekly_brief_subscribers LIKE 'status'")->fetch(PDO::FETCH_ASSOC);
    if ($col && stripos((string)($col['Type'] ?? ''), "'pending'") === false) {
        $db->exec("ALTER TABLE weekly_brief_subscribers
                   MODIFY status ENUM('pending','active','unsubscribed') NOT NULL DEFAULT 'pending'");
    }
    foreach ([
        'confirm_token'   => "ADD COLUMN confirm_token CHAR(64) NULL AFTER unsubscribe_token",
        'confirm_sent_at' => "ADD COLUMN confirm_sent_at DATETIME NULL AFTER confirm_token",
        'confirmed_at'    => "ADD COLUMN confirmed_at DATETIME NULL AFTER confirm_sent_at",
    ] as $name => $ddl) {
        if (!$db->query("SHOW COLUMNS FROM weekly_brief_subscribers LIKE " . $db->quote($name))->fetch()) {
            $db->exec("ALTER TABLE weekly_brief_subscribers $ddl");
        }
    }
    $idx = $db->query("SHOW INDEX FROM weekly_brief_subscribers WHERE Key_name='uq_brief_confirm'")->fetch();
    if (!$idx) {
        $db->exec("ALTER TABLE weekly_brief_subscribers ADD UNIQUE KEY uq_brief_confirm (confirm_token)");
    }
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

/* ------------------------------------------------------------- wording -- */
/* One message table so the confirmation email and the page that reports it
 * always say the same thing, in the language the visitor was reading. */
const BRIEF_I18N = [
    'en' => [
        'subject'    => 'Confirm your Weekly Regional Bite Brief',
        'title'      => 'One click to confirm',
        'intro'      => 'Confirm this address to start receiving the Weekly Regional Bite Brief for your region:',
        'button'     => 'Confirm my subscription',
        'ignore'     => 'If you did not ask for this, ignore this email — nothing is sent to an unconfirmed address, and the request expires on its own.',
        'source'     => 'You signed up at blueseasfishing.com.',
        'pending'    => 'Almost done — check your inbox for a confirmation link from contact@blueseasfishing.com.',
        'resent'     => 'A confirmation email is already on its way. Check your inbox (and the spam folder) for the link.',
        'active'     => 'This address is already subscribed and confirmed.',
        'doneTitle'  => 'You are confirmed',
        'doneBody'   => 'The next Weekly Regional Bite Brief will arrive in your inbox.',
        'badTitle'   => 'That link has expired',
        'badBody'    => 'Confirmation links are valid for 14 days. Enter your address again and we will send a fresh one.',
        'back'       => 'Back to subscriptions',
        'unsubTitle' => 'Unsubscribed',
        'unsubBody'  => 'You will not receive the weekly brief again. You can re-subscribe at any time.',
    ],
    'es' => [
        'subject'    => 'Confirma tu resumen semanal de pesca',
        'title'      => 'Un clic para confirmar',
        'intro'      => 'Confirma esta dirección para empezar a recibir el resumen semanal de pesca de tu región:',
        'button'     => 'Confirmar mi suscripción',
        'ignore'     => 'Si no lo pediste, ignora este correo: no se envía nada a una dirección sin confirmar y la solicitud caduca sola.',
        'source'     => 'Te suscribiste en blueseasfishing.com.',
        'pending'    => 'Ya casi está: busca en tu bandeja de entrada el enlace de confirmación de contact@blueseasfishing.com.',
        'resent'     => 'Ya hay un correo de confirmación en camino. Revisa tu bandeja de entrada (y el spam).',
        'active'     => 'Esta dirección ya está suscrita y confirmada.',
        'doneTitle'  => 'Confirmado',
        'doneBody'   => 'El próximo resumen semanal llegará a tu bandeja de entrada.',
        'badTitle'   => 'El enlace ha caducado',
        'badBody'    => 'Los enlaces de confirmación duran 14 días. Introduce tu dirección otra vez y te enviamos uno nuevo.',
        'back'       => 'Volver a suscripciones',
        'unsubTitle' => 'Suscripción cancelada',
        'unsubBody'  => 'No volverás a recibir el resumen semanal. Puedes suscribirte de nuevo cuando quieras.',
    ],
    'de' => [
        'subject'    => 'Bestätige deinen wöchentlichen Angel-Kurzbrief',
        'title'      => 'Ein Klick zur Bestätigung',
        'intro'      => 'Bestätige diese Adresse, um den wöchentlichen Kurzbrief für deine Region zu erhalten:',
        'button'     => 'Anmeldung bestätigen',
        'ignore'     => 'Wenn du das nicht angefordert hast, ignoriere diese E-Mail – an unbestätigte Adressen wird nichts gesendet, und die Anfrage verfällt von selbst.',
        'source'     => 'Du hast dich auf blueseasfishing.com angemeldet.',
        'pending'    => 'Fast geschafft – öffne dein Postfach und klicke auf den Bestätigungslink von contact@blueseasfishing.com.',
        'resent'     => 'Eine Bestätigungs-E-Mail ist bereits unterwegs. Prüfe Posteingang und Spamordner.',
        'active'     => 'Diese Adresse ist bereits angemeldet und bestätigt.',
        'doneTitle'  => 'Bestätigt',
        'doneBody'   => 'Der nächste wöchentliche Kurzbrief landet in deinem Postfach.',
        'badTitle'   => 'Dieser Link ist abgelaufen',
        'badBody'    => 'Bestätigungslinks gelten 14 Tage. Gib deine Adresse erneut ein, dann senden wir einen neuen.',
        'back'       => 'Zurück zu den Abos',
        'unsubTitle' => 'Abgemeldet',
        'unsubBody'  => 'Du erhältst den wöchentlichen Kurzbrief nicht mehr. Du kannst dich jederzeit neu anmelden.',
    ],
    'fr' => [
        'subject'    => 'Confirmez votre bulletin hebdomadaire de pêche',
        'title'      => 'Un clic pour confirmer',
        'intro'      => 'Confirmez cette adresse pour recevoir le bulletin hebdomadaire de votre région :',
        'button'     => 'Confirmer mon abonnement',
        'ignore'     => "Si vous n'avez rien demandé, ignorez cet e-mail : rien n'est envoyé à une adresse non confirmée et la demande expire d'elle-même.",
        'source'     => 'Vous vous êtes inscrit sur blueseasfishing.com.',
        'pending'    => 'Presque terminé : cherchez dans votre boîte de réception le lien de confirmation de contact@blueseasfishing.com.',
        'resent'     => 'Un e-mail de confirmation est déjà en route. Vérifiez votre boîte de réception et les indésirables.',
        'active'     => 'Cette adresse est déjà abonnée et confirmée.',
        'doneTitle'  => 'Confirmé',
        'doneBody'   => 'Le prochain bulletin hebdomadaire arrivera dans votre boîte de réception.',
        'badTitle'   => 'Ce lien a expiré',
        'badBody'    => "Les liens de confirmation valent 14 jours. Saisissez à nouveau votre adresse et nous en enverrons un nouveau.",
        'back'       => 'Retour aux abonnements',
        'unsubTitle' => 'Désabonné',
        'unsubBody'  => 'Vous ne recevrez plus le bulletin hebdomadaire. Vous pouvez vous réabonner à tout moment.',
    ],
    'pt' => [
        'subject'    => 'Confirme o seu resumo semanal de pesca',
        'title'      => 'Um clique para confirmar',
        'intro'      => 'Confirme este endereço para começar a receber o resumo semanal da sua região:',
        'button'     => 'Confirmar a minha subscrição',
        'ignore'     => 'Se não pediu isto, ignore este e-mail — nada é enviado para um endereço não confirmado e o pedido expira sozinho.',
        'source'     => 'Inscreveu-se em blueseasfishing.com.',
        'pending'    => 'Quase pronto — procure na caixa de entrada o link de confirmação de contact@blueseasfishing.com.',
        'resent'     => 'Já está a caminho um e-mail de confirmação. Verifique a caixa de entrada e o spam.',
        'active'     => 'Este endereço já está subscrito e confirmado.',
        'doneTitle'  => 'Confirmado',
        'doneBody'   => 'O próximo resumo semanal vai chegar à sua caixa de entrada.',
        'badTitle'   => 'Esse link expirou',
        'badBody'    => 'Os links de confirmação duram 14 dias. Introduza o seu endereço outra vez e enviamos um novo.',
        'back'       => 'Voltar às subscrições',
        'unsubTitle' => 'Subscrição cancelada',
        'unsubBody'  => 'Deixará de receber o resumo semanal. Pode voltar a subscrever quando quiser.',
    ],
    'ru' => [
        'subject'    => 'Подтвердите еженедельную сводку о рыбалке',
        'title'      => 'Один клик для подтверждения',
        'intro'      => 'Подтвердите этот адрес, чтобы получать еженедельную сводку по вашему региону:',
        'button'     => 'Подтвердить подписку',
        'ignore'     => 'Если вы этого не просили, просто проигнорируйте письмо: на неподтверждённые адреса ничего не отправляется, а заявка истекает сама.',
        'source'     => 'Вы подписались на blueseasfishing.com.',
        'pending'    => 'Почти готово — найдите в почте письмо с ссылкой подтверждения от contact@blueseasfishing.com.',
        'resent'     => 'Письмо с подтверждением уже отправлено. Проверьте входящие и папку спама.',
        'active'     => 'Этот адрес уже подписан и подтверждён.',
        'doneTitle'  => 'Подписка подтверждена',
        'doneBody'   => 'Следующая еженедельная сводка придёт на вашу почту.',
        'badTitle'   => 'Срок ссылки истёк',
        'badBody'    => 'Ссылки подтверждения действуют 14 дней. Введите адрес снова — мы отправим новую.',
        'back'       => 'К подпискам',
        'unsubTitle' => 'Подписка отменена',
        'unsubBody'  => 'Вы больше не будете получать еженедельную сводку. Подписаться снова можно в любой момент.',
    ],
    'el' => [
        'subject'    => 'Επιβεβαιώστε το εβδομαδιαίο δελτίο αλιείας',
        'title'      => 'Ένα κλικ για επιβεβαίωση',
        'intro'      => 'Επιβεβαιώστε αυτή τη διεύθυνση για να λαμβάνετε το εβδομαδιαίο δελτίο της περιοχής σας:',
        'button'     => 'Επιβεβαίωση συνδρομής',
        'ignore'     => 'Αν δεν το ζητήσατε, αγνοήστε το μήνυμα — σε μη επιβεβαιωμένες διευθύνσεις δεν αποστέλλεται τίποτα και το αίτημα λήγει μόνο του.',
        'source'     => 'Εγγραφήκατε στο blueseasfishing.com.',
        'pending'    => 'Σχεδόν έτοιμο — ελέγξτε τα εισερχόμενά σας για τον σύνδεσμο επιβεβαίωσης από contact@blueseasfishing.com.',
        'resent'     => 'Ένα email επιβεβαίωσης είναι ήδη καθ’ οδόν. Ελέγξτε εισερχόμενα και spam.',
        'active'     => 'Αυτή η διεύθυνση είναι ήδη εγγεγραμμένη και επιβεβαιωμένη.',
        'doneTitle'  => 'Επιβεβαιώθηκε',
        'doneBody'   => 'Το επόμενο εβδομαδιαίο δελτίο θα φτάσει στα εισερχόμενά σας.',
        'badTitle'   => 'Ο σύνδεσμος έληξε',
        'badBody'    => 'Οι σύνδεσμοι επιβεβαίωσης ισχύουν 14 ημέρες. Εισαγάγετε ξανά τη διεύθυνσή σας και θα στείλουμε νέο.',
        'back'       => 'Πίσω στις συνδρομές',
        'unsubTitle' => 'Διαγραφή συνδρομής',
        'unsubBody'  => 'Δεν θα λαμβάνετε πλέον το εβδομαδιαίο δελτίο. Μπορείτε να εγγραφείτε ξανά οποτεδήποτε.',
    ],
    'ar' => [
        'subject'    => 'أكّد موجز الصيد الأسبوعي',
        'title'      => 'نقرة واحدة للتأكيد',
        'intro'      => 'أكّد هذا العنوان لتبدأ باستلام موجز الصيد الأسبوعي لمنطقتك:',
        'button'     => 'تأكيد الاشتراك',
        'ignore'     => 'إن لم تطلب هذا فتجاهل الرسالة — لا يُرسل شيء إلى عنوان غير مؤكد، وينتهي الطلب من تلقاء نفسه.',
        'source'     => 'اشتركت عبر blueseasfishing.com.',
        'pending'    => 'أوشكت على الانتهاء — تحقّق من بريدك بحثًا عن رابط التأكيد من contact@blueseasfishing.com.',
        'resent'     => 'رسالة التأكيد في طريقها إليك. تحقّق من الوارد ومن مجلد الرسائل غير المرغوبة.',
        'active'     => 'هذا العنوان مشترك ومؤكد بالفعل.',
        'doneTitle'  => 'تم التأكيد',
        'doneBody'   => 'سيصل الموجز الأسبوعي القادم إلى بريدك.',
        'badTitle'   => 'انتهت صلاحية الرابط',
        'badBody'    => 'صلاحية روابط التأكيد 14 يومًا. أدخل عنوانك مرة أخرى وسنرسل رابطًا جديدًا.',
        'back'       => 'العودة إلى الاشتراكات',
        'unsubTitle' => 'تم إلغاء الاشتراك',
        'unsubBody'  => 'لن تستلم الموجز الأسبوعي بعد الآن. يمكنك الاشتراك مجددًا في أي وقت.',
    ],
];

function briefLang(string $raw): array {
    $lang = strtolower(substr(preg_replace('/[^a-zA-Z-]/', '', $raw) ?: 'en', 0, 2));
    return [BRIEF_I18N[$lang] ?? BRIEF_I18N['en'], $lang];
}

/* ------------------------------------------------------------ throttle -- */
/* The signup form sends mail, so it is a relay-abuse target. Cap requests per
 * address per hour; the counters live outside the web root like admin.php's. */
function briefThrottle(string $bucket, int $limit, int $windowSec): bool {
    $file = sys_get_temp_dir() . '/bsf-brief-throttle.json';
    $now = time();
    $all = is_readable($file) ? (json_decode((string)file_get_contents($file), true) ?: []) : [];
    $all = array_filter($all, fn($ts) => is_array($ts));
    $hits = array_values(array_filter($all[$bucket] ?? [], fn($ts) => $now - (int)$ts < $windowSec));
    if (count($hits) >= $limit) return false;
    $hits[] = $now;
    $all[$bucket] = $hits;
    foreach ($all as $k => $ts) { // keep the file from growing without bound
        if ($bucket !== $k && !array_filter($ts, fn($t) => $now - (int)$t < 86400)) unset($all[$k]);
    }
    @file_put_contents($file, json_encode($all), LOCK_EX);
    return true;
}

function briefIp(): string {
    foreach (['HTTP_CF_CONNECTING_IP', 'HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR'] as $k) {
        if (!empty($_SERVER[$k])) {
            return trim(explode(',', (string)$_SERVER[$k])[0]);
        }
    }
    return 'unknown';
}

function briefSendConfirm(string $to, string $confirmUrl, string $unsubUrl, string $region, array $t): bool {
    if (!bsfSmtpReady()) {
        error_log('Blue Seas brief confirm: SMTP relay not configured; cannot send confirmation to ' . $to);
        return false;
    }
    $from = bsfEnv('NEWSLETTER_FROM') ?: 'contact@blueseasfishing.com';
    $fromName = bsfEnv('NEWSLETTER_FROM_NAME') ?: 'Blue Seas Fishing';
    $postal = bsfEnv('NEWSLETTER_POSTAL');

    $lines = [
        $t['title'],
        '',
        $t['intro'],
        '   ' . $region,
        '',
        $t['button'] . ':',
        $confirmUrl,
        '',
        $t['ignore'],
        '',
        $t['source'],
    ];
    if ($postal !== '') {
        $lines[] = $postal;
    }
    $lines[] = 'Unsubscribe: ' . $unsubUrl;

    $headers = implode("\r\n", [
        'From: ' . '"' . str_replace('"', '', $fromName) . '" <' . $from . '>',
        'To: <' . $to . '>',
        'Reply-To: <' . $from . '>',
        'MIME-Version: 1.0',
        'Content-Type: text/plain; charset=UTF-8',
        'Content-Transfer-Encoding: 8bit',
        'List-Unsubscribe: <mailto:' . $from . '?subject=unsubscribe>, <' . $unsubUrl . '>',
        'X-BSF-Brief: confirm',
    ]);

    [$status, $err] = bsfSmtpSend($to, $t['subject'], $headers, implode("\r\n", $lines));
    if ($status < 200 || $status >= 300) {
        error_log('Blue Seas brief confirm send failed for ' . $to . ': ' . $status . ' ' . $err);
        return false;
    }
    return true;
}

/* ---------------------------------------------------------------- routes -- */
$action = $_GET['action'] ?? $_POST['action'] ?? 'status';
$siteUrl = 'https://www.blueseasfishing.com';

try {
    $db = bsfDb();
    briefTable($db);
    briefMigrate($db);

    /* ---------------------------------------------------- confirm (click) -- */
    if ($action === 'confirm') {
        $token = trim((string)($_GET['token'] ?? ''));
        [$t, $lang] = briefLang((string)($_GET['lang'] ?? 'en'));
        $ok = false;
        if (preg_match('/^[a-f0-9]{64}$/', $token)) {
            $st = $db->prepare("SELECT id, email, unsubscribe_token FROM weekly_brief_subscribers
                                WHERE confirm_token=? AND (confirm_sent_at IS NULL OR confirm_sent_at > NOW() - INTERVAL 14 DAY)
                                LIMIT 1");
            $st->execute([$token]);
            if ($row = $st->fetch()) {
                $up = $db->prepare("UPDATE weekly_brief_subscribers
                                    SET status='active', confirmed_at=NOW(), confirm_token=NULL,
                                        unsubscribed_at=NULL
                                    WHERE id=?");
                $up->execute([$row['id']]);
                /* Proven mailbox: their own click outranks an old bounce, which is
                 * the only moment that is true — not the form submission. */
                try {
                    $db->prepare('DELETE FROM newsletter_suppressions WHERE email=?')->execute([$row['email']]);
                } catch (Throwable $e) {
                    /* suppression table not created yet */
                }
                $ok = true;
            }
        }
        if ($ok) {
            bPage($lang, $t['doneTitle'], '<p>' . htmlspecialchars($t['doneBody']) . '</p>'
                . '<p><a class="btn" href="' . $siteUrl . '/subscribe.html">' . htmlspecialchars($t['back']) . '</a></p>');
        }
        bPage($lang, $t['badTitle'], '<p>' . htmlspecialchars($t['badBody']) . '</p>'
            . '<p><a class="btn" href="' . $siteUrl . '/subscribe.html">' . htmlspecialchars($t['back']) . '</a></p>');
    }

    /* ------------------------------------------------------------ subscribe -- */
    if ($action === 'subscribe') {
        // Honeypot: answer as if accepted so a bot cannot tell it failed, but
        // write nothing and mail nothing.
        if (!empty($_POST['website']) || !empty($_POST['hp_name'])) {
            bOut(true, ['status' => 'pending', 'message' => BRIEF_I18N['en']['pending']]);
        }

        $email   = strtolower(trim((string)($_POST['email'] ?? '')));
        $region  = trim((string)($_POST['region'] ?? ''));
        $consent = (string)($_POST['consent'] ?? '');
        $source  = substr(trim((string)($_POST['source'] ?? 'members-area')), 0, 100);
        [$t, $lang] = briefLang((string)($_POST['lang'] ?? ($_SERVER['HTTP_X_BSF_LANG'] ?? 'en')));

        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) bOut(false, 'Enter a valid email address.', 422);
        if ($consent !== 'yes') bOut(false, 'Please agree to receive the weekly brief.', 422);
        if (!in_array($region, validRegions(), true)) bOut(false, 'Unknown region.', 422);

        $st = $db->prepare("SELECT id, status, unsubscribe_token, confirm_token, confirm_sent_at
                            FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $row = $st->fetch();

        if ($row && $row['status'] === 'active') {
            bOut(true, [
                'email' => $email, 'status' => 'active', 'message' => $t['active'],
                'unsubscribe_url' => '/api/brief-subscribe.php?action=unsubscribe&token=' . $row['unsubscribe_token'],
            ]);
        }

        // Re-sending on every submit turns the form into a mail cannon; a click
        // on the previous link still works, so simply report it is on its way.
        $recent = $row && $row['confirm_sent_at'] && (time() - strtotime((string)$row['confirm_sent_at'])) < 600;
        if ($recent && !empty($row['confirm_token'])) {
            bOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!briefThrottle('signup:' . $email, 4, 3600)) {
            bOut(true, ['email' => $email, 'status' => 'pending', 'message' => $t['resent']]);
        }
        if (!briefThrottle('ip:' . briefIp(), 12, 3600)) {
            bOut(false, 'Too many signups from this connection. Try again later.', 429);
        }

        /* A suppressed address already rejected our mail. Mailing it a
         * confirmation would only manufacture another bounce, so the row is
         * recorded and left unconfirmed: it can never send, and nothing leaves
         * the server. Same answer as a normal signup, so the form cannot be used
         * to probe which addresses are on the suppression list. */
        $isSuppressed = false;
        try {
            $st = $db->prepare('SELECT 1 FROM newsletter_suppressions WHERE email=? LIMIT 1');
            $st->execute([$email]);
            $isSuppressed = (bool)$st->fetchColumn();
        } catch (Throwable $e) {
            $isSuppressed = false; // suppression table not created yet
        }

        $confirm = bin2hex(random_bytes(32));
        $consentText = 'Double opt-in: Weekly Regional Bite Brief (' . $region . ')';
        $st = $db->prepare("INSERT INTO weekly_brief_subscribers
                (email, region, status, consent_text, consent_at, source, unsubscribe_token,
                 confirm_token, confirm_sent_at, confirmed_at, unsubscribed_at)
                VALUES (?,?,'pending',?,NOW(),?,?,?,NOW(),NULL,NULL)
                ON DUPLICATE KEY UPDATE region=VALUES(region), status='pending',
                    consent_text=VALUES(consent_text), consent_at=NOW(), source=VALUES(source),
                    confirm_token=VALUES(confirm_token), confirm_sent_at=NOW(),
                    confirmed_at=NULL, unsubscribed_at=NULL");
        $st->execute([$email, $region, $consentText, $source, bin2hex(random_bytes(32)), $confirm]);

        $st = $db->prepare("SELECT region, unsubscribe_token FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $saved = $st->fetch() ?: ['region' => $region, 'unsubscribe_token' => ''];

        $confirmUrl = $siteUrl . '/api/brief-subscribe.php?action=confirm&token=' . $confirm . '&lang=' . $lang;
        $unsubUrl = $siteUrl . '/api/brief-subscribe.php?action=unsubscribe&token=' . $saved['unsubscribe_token'];
        $sent = $isSuppressed ? true : briefSendConfirm($email, $confirmUrl, $unsubUrl, (string)$saved['region'], $t);

        if (!$sent) {
            // Say so instead of pretending: an unconfirmed address is never mailed.
            bOut(false, 'We could not send the confirmation email just now. Please try again in a few minutes.', 503);
        }

        bOut(true, [
            'email' => $email,
            'region' => $saved['region'],
            'status' => 'pending',
            'message' => $t['pending'],
            'unsubscribe_url' => '/api/brief-subscribe.php?action=unsubscribe&token=' . $saved['unsubscribe_token'],
        ]);
    }

    if ($action === 'unsubscribe') {
        $token = trim((string)($_GET['token'] ?? ''));
        [, $lang] = briefLang((string)($_GET['lang'] ?? 'en'));
        $t = BRIEF_I18N[$lang] ?? BRIEF_I18N['en'];
        if (!preg_match('/^[a-f0-9]{64}$/', $token)) {
            if (($_GET['format'] ?? '') === 'json') bOut(false, 'Bad token.', 422);
            bPage($lang, $t['badTitle'], '<p>' . htmlspecialchars($t['badBody']) . '</p>');
        }
        $st = $db->prepare("UPDATE weekly_brief_subscribers
                            SET status='unsubscribed', unsubscribed_at=NOW(), confirm_token=NULL
                            WHERE unsubscribe_token=?");
        $st->execute([$token]);
        if (($_GET['format'] ?? '') === 'json') bOut(true, ['unsubscribed' => $st->rowCount() > 0]);
        // A one-click unsubscribe in a mail client must not need JavaScript.
        bPage($lang, $t['unsubTitle'], '<p>' . htmlspecialchars($t['unsubBody']) . '</p>');
    }

    if ($action === 'status') {
        $email = strtolower(trim((string)($_GET['email'] ?? '')));
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) bOut(false, 'Enter a valid email address.', 422);
        $st = $db->prepare("SELECT email, region, status FROM weekly_brief_subscribers WHERE email=? LIMIT 1");
        $st->execute([$email]);
        $row = $st->fetch() ?: null;
        bOut(true, $row ?: ['email' => $email, 'region' => null, 'status' => 'none']);
    }

    bOut(false, 'Unknown action', 400);
} catch (Throwable $e) {
    error_log('Blue Seas brief-subscribe failure: ' . $e->getMessage());
    bOut(false, 'Service temporarily unavailable', 500);
}
