<?php
/** optin.php — shared double opt-in machinery for both mailing lists.
 *
 *  Included by api/brief-subscribe.php (weekly brief) and api/newsletter.php
 *  (monthly issue). Both lists need exactly the same three things, and keeping
 *  them here means a fix to one is a fix to both:
 *
 *    - the wording of the confirmation email and the click-through pages, in
 *      the language of the page the person signed up on;
 *    - creation/upgrade of the confirm_token + confirmed_at columns and the
 *      'pending' status value on a table that predates double opt-in;
 *    - the per-address / per-IP throttle, because a signup form that sends mail
 *      is a relay-abuse target.
 *
 *  bsfEnv() and bsfSmtpSend()/bsfSmtpReady() come from the caller: smtp-relay.php
 *  expects bsfEnv() to exist (newsletter-cron.php defines it, the two signup
 *  endpoints define it below), so nothing here reads secrets on its own.
 */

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

/* -------------------------------------------------------------- wording -- */
const OPTIN_I18N = [
    'en' => [
        'title' => 'One click to confirm', 'button' => 'Confirm my subscription',
        'ignore' => 'If you did not ask for this, ignore this email — nothing is sent to an unconfirmed address, and the request expires on its own.',
        'source' => 'You signed up at blueseasfishing.com.',
        'pending' => 'Almost done — check your inbox for a confirmation link from contact@blueseasfishing.com.',
        'resent' => 'A confirmation email is already on its way. Check your inbox (and the spam folder) for the link.',
        'active' => 'This address is already subscribed and confirmed.',
        'doneTitle' => 'You are confirmed', 'doneBody' => 'The next issue will arrive in your inbox.',
        'badTitle' => 'That link has expired',
        'badBody' => 'Confirmation links are valid for 14 days. Enter your address again and we will send a fresh one.',
        'back' => 'Back to subscriptions',
        'unsubTitle' => 'Unsubscribed', 'unsubBody' => 'You will not receive this email again. You can re-subscribe at any time.',
        'brief' => ['subject' => 'Confirm your Weekly Regional Bite Brief',
                    'intro' => 'Confirm this address to start receiving the Weekly Regional Bite Brief for your region:'],
        'monthly' => ['subject' => 'Confirm your Blue Seas Fishing newsletter',
                      'intro' => 'Confirm this address to start receiving the monthly newsletter:'],
    ],
    'es' => [
        'title' => 'Un clic para confirmar', 'button' => 'Confirmar mi suscripción',
        'ignore' => 'Si no lo pediste, ignora este correo: no se envía nada a una dirección sin confirmar y la solicitud caduca sola.',
        'source' => 'Te suscribiste en blueseasfishing.com.',
        'pending' => 'Ya casi está: busca en tu bandeja de entrada el enlace de confirmación de contact@blueseasfishing.com.',
        'resent' => 'Ya hay un correo de confirmación en camino. Revisa tu bandeja de entrada (y el spam).',
        'active' => 'Esta dirección ya está suscrita y confirmada.',
        'doneTitle' => 'Confirmado', 'doneBody' => 'El próximo número llegará a tu bandeja de entrada.',
        'badTitle' => 'El enlace ha caducado',
        'badBody' => 'Los enlaces de confirmación duran 14 días. Introduce tu dirección otra vez y te enviamos uno nuevo.',
        'back' => 'Volver a suscripciones',
        'unsubTitle' => 'Suscripción cancelada', 'unsubBody' => 'No volverás a recibir este correo. Puedes suscribirte de nuevo cuando quieras.',
        'brief' => ['subject' => 'Confirma tu resumen semanal de pesca',
                    'intro' => 'Confirma esta dirección para empezar a recibir el resumen semanal de pesca de tu región:'],
        'monthly' => ['subject' => 'Confirma tu boletín mensual de pesca',
                      'intro' => 'Confirma esta dirección para empezar a recibir el boletín mensual:'],
    ],
    'de' => [
        'title' => 'Ein Klick zur Bestätigung', 'button' => 'Anmeldung bestätigen',
        'ignore' => 'Wenn du das nicht angefordert hast, ignoriere diese E-Mail – an unbestätigte Adressen wird nichts gesendet, und die Anfrage verfällt von selbst.',
        'source' => 'Du hast dich auf blueseasfishing.com angemeldet.',
        'pending' => 'Fast geschafft – öffne dein Postfach und klicke auf den Bestätigungslink von contact@blueseasfishing.com.',
        'resent' => 'Eine Bestätigungs-E-Mail ist bereits unterwegs. Prüfe Posteingang und Spamordner.',
        'active' => 'Diese Adresse ist bereits angemeldet und bestätigt.',
        'doneTitle' => 'Bestätigt', 'doneBody' => 'Die nächste Ausgabe landet in deinem Postfach.',
        'badTitle' => 'Dieser Link ist abgelaufen',
        'badBody' => 'Bestätigungslinks gelten 14 Tage. Gib deine Adresse erneut ein, dann senden wir einen neuen.',
        'back' => 'Zurück zu den Abos',
        'unsubTitle' => 'Abgemeldet', 'unsubBody' => 'Du erhältst diese E-Mail nicht mehr. Du kannst dich jederzeit neu anmelden.',
        'brief' => ['subject' => 'Bestätige deinen wöchentlichen Angel-Kurzbrief',
                    'intro' => 'Bestätige diese Adresse, um den wöchentlichen Kurzbrief für deine Region zu erhalten:'],
        'monthly' => ['subject' => 'Bestätige den monatlichen Angel-Newsletter',
                      'intro' => 'Bestätige diese Adresse, um den monatlichen Newsletter zu erhalten:'],
    ],
    'fr' => [
        'title' => 'Un clic pour confirmer', 'button' => 'Confirmer mon abonnement',
        'ignore' => "Si vous n'avez rien demandé, ignorez cet e-mail : rien n'est envoyé à une adresse non confirmée et la demande expire d'elle-même.",
        'source' => 'Vous vous êtes inscrit sur blueseasfishing.com.',
        'pending' => 'Presque terminé : cherchez dans votre boîte de réception le lien de confirmation de contact@blueseasfishing.com.',
        'resent' => 'Un e-mail de confirmation est déjà en route. Vérifiez votre boîte de réception et les indésirables.',
        'active' => 'Cette adresse est déjà abonnée et confirmée.',
        'doneTitle' => 'Confirmé', 'doneBody' => 'Le prochain numéro arrivera dans votre boîte de réception.',
        'badTitle' => 'Ce lien a expiré',
        'badBody' => "Les liens de confirmation valent 14 jours. Saisissez à nouveau votre adresse et nous en enverrons un nouveau.",
        'back' => 'Retour aux abonnements',
        'unsubTitle' => 'Désabonné', 'unsubBody' => 'Vous ne recevrez plus cet e-mail. Vous pouvez vous réabonner à tout moment.',
        'brief' => ['subject' => 'Confirmez votre bulletin hebdomadaire de pêche',
                    'intro' => 'Confirmez cette adresse pour recevoir le bulletin hebdomadaire de votre région :'],
        'monthly' => ['subject' => 'Confirmez votre lettre mensuelle de pêche',
                      'intro' => 'Confirmez cette adresse pour recevoir la lettre mensuelle :'],
    ],
    'pt' => [
        'title' => 'Um clique para confirmar', 'button' => 'Confirmar a minha subscrição',
        'ignore' => 'Se não pediu isto, ignore este e-mail — nada é enviado para um endereço não confirmado e o pedido expira sozinho.',
        'source' => 'Inscreveu-se em blueseasfishing.com.',
        'pending' => 'Quase pronto — procure na caixa de entrada o link de confirmação de contact@blueseasfishing.com.',
        'resent' => 'Já está a caminho um e-mail de confirmação. Verifique a caixa de entrada e o spam.',
        'active' => 'Este endereço já está subscrito e confirmado.',
        'doneTitle' => 'Confirmado', 'doneBody' => 'A próxima edição vai chegar à sua caixa de entrada.',
        'badTitle' => 'Esse link expirou',
        'badBody' => 'Os links de confirmação duram 14 dias. Introduza o seu endereço outra vez e enviamos um novo.',
        'back' => 'Voltar às subscrições',
        'unsubTitle' => 'Subscrição cancelada', 'unsubBody' => 'Deixará de receber este e-mail. Pode voltar a subscrever quando quiser.',
        'brief' => ['subject' => 'Confirme o seu resumo semanal de pesca',
                    'intro' => 'Confirme este endereço para começar a receber o resumo semanal da sua região:'],
        'monthly' => ['subject' => 'Confirme o boletim mensal de pesca',
                      'intro' => 'Confirme este endereço para começar a receber o boletim mensal:'],
    ],
    'ru' => [
        'title' => 'Один клик для подтверждения', 'button' => 'Подтвердить подписку',
        'ignore' => 'Если вы этого не просили, просто проигнорируйте письмо: на неподтверждённые адреса ничего не отправляется, а заявка истекает сама.',
        'source' => 'Вы подписались на blueseasfishing.com.',
        'pending' => 'Почти готово — найдите в почте письмо со ссылкой подтверждения от contact@blueseasfishing.com.',
        'resent' => 'Письмо с подтверждением уже отправлено. Проверьте входящие и папку спама.',
        'active' => 'Этот адрес уже подписан и подтверждён.',
        'doneTitle' => 'Подписка подтверждена', 'doneBody' => 'Следующий выпуск придёт на вашу почту.',
        'badTitle' => 'Срок ссылки истёк',
        'badBody' => 'Ссылки подтверждения действуют 14 дней. Введите адрес снова — мы отправим новую.',
        'back' => 'К подпискам',
        'unsubTitle' => 'Подписка отменена', 'unsubBody' => 'Вы больше не будете получать это письмо. Подписаться снова можно в любой момент.',
        'brief' => ['subject' => 'Подтвердите еженедельную сводку о рыбалке',
                    'intro' => 'Подтвердите этот адрес, чтобы получать еженедельную сводку по вашему региону:'],
        'monthly' => ['subject' => 'Подтвердите ежемесячную рассылку о рыбалке',
                      'intro' => 'Подтвердите этот адрес, чтобы получать ежемесячную рассылку:'],
    ],
    'el' => [
        'title' => 'Ένα κλικ για επιβεβαίωση', 'button' => 'Επιβεβαίωση συνδρομής',
        'ignore' => 'Αν δεν το ζητήσατε, αγνοήστε το μήνυμα — σε μη επιβεβαιωμένες διευθύνσεις δεν αποστέλλεται τίποτα και το αίτημα λήγει μόνο του.',
        'source' => 'Εγγραφήκατε στο blueseasfishing.com.',
        'pending' => 'Σχεδόν έτοιμο — ελέγξτε τα εισερχόμενά σας για τον σύνδεσμο επιβεβαίωσης από contact@blueseasfishing.com.',
        'resent' => 'Ένα email επιβεβαίωσης είναι ήδη καθ’ οδόν. Ελέγξτε εισερχόμενα και spam.',
        'active' => 'Αυτή η διεύθυνση είναι ήδη εγγεγραμμένη και επιβεβαιωμένη.',
        'doneTitle' => 'Επιβεβαιώθηκε', 'doneBody' => 'Το επόμενο τεύχος θα φτάσει στα εισερχόμενά σας.',
        'badTitle' => 'Ο σύνδεσμος έληξε',
        'badBody' => 'Οι σύνδεσμοι επιβεβαίωσης ισχύουν 14 ημέρες. Εισαγάγετε ξανά τη διεύθυνσή σας και θα στείλουμε νέο.',
        'back' => 'Πίσω στις συνδρομές',
        'unsubTitle' => 'Διαγραφή συνδρομής', 'unsubBody' => 'Δεν θα λαμβάνετε πλέον αυτό το μήνυμα. Μπορείτε να εγγραφείτε ξανά οποτεδήποτε.',
        'brief' => ['subject' => 'Επιβεβαιώστε το εβδομαδιαίο δελτίο αλιείας',
                    'intro' => 'Επιβεβαιώστε αυτή τη διεύθυνση για να λαμβάνετε το εβδομαδιαίο δελτίο της περιοχής σας:'],
        'monthly' => ['subject' => 'Επιβεβαιώστε το μηνιαίο δελτίο αλιείας',
                      'intro' => 'Επιβεβαιώστε αυτή τη διεύθυνση για να λαμβάνετε το μηνιαίο δελτίο:'],
    ],
    'ar' => [
        'title' => 'نقرة واحدة للتأكيد', 'button' => 'تأكيد الاشتراك',
        'ignore' => 'إن لم تطلب هذا فتجاهل الرسالة — لا يُرسل شيء إلى عنوان غير مؤكد، وينتهي الطلب من تلقاء نفسه.',
        'source' => 'اشتركت عبر blueseasfishing.com.',
        'pending' => 'أوشكت على الانتهاء — تحقّق من بريدك بحثًا عن رابط التأكيد من contact@blueseasfishing.com.',
        'resent' => 'رسالة التأكيد في طريقها إليك. تحقّق من الوارد ومن مجلد الرسائل غير المرغوبة.',
        'active' => 'هذا العنوان مشترك ومؤكد بالفعل.',
        'doneTitle' => 'تم التأكيد', 'doneBody' => 'سيصل العدد القادم إلى بريدك.',
        'badTitle' => 'انتهت صلاحية الرابط',
        'badBody' => 'صلاحية روابط التأكيد 14 يومًا. أدخل عنوانك مرة أخرى وسنرسل رابطًا جديدًا.',
        'back' => 'العودة إلى الاشتراكات',
        'unsubTitle' => 'تم إلغاء الاشتراك', 'unsubBody' => 'لن تستلم هذه الرسالة بعد الآن. يمكنك الاشتراك مجددًا في أي وقت.',
        'brief' => ['subject' => 'أكّد موجز الصيد الأسبوعي',
                    'intro' => 'أكّد هذا العنوان لتبدأ باستلام موجز الصيد الأسبوعي لمنطقتك:'],
        'monthly' => ['subject' => 'أكّد النشرة الشهرية للصيد',
                      'intro' => 'أكّد هذا العنوان لتبدأ باستلام النشرة الشهرية:'],
    ],
];

function optinLang(string $raw): string {
    $lang = strtolower(substr(preg_replace('/[^a-zA-Z-]/', '', $raw) ?: 'en', 0, 2));
    return isset(OPTIN_I18N[$lang]) ? $lang : 'en';
}

function optinStrings(string $lang): array {
    return OPTIN_I18N[$lang] ?? OPTIN_I18N['en'];
}

/** One page of plain HTML for the confirm/unsubscribe clicks. */
function optinPage(string $lang, string $title, string $body): void {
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

/* ------------------------------------------------------------- throttle -- */
/* Signup sends mail, so it is a relay-abuse target. Counters live outside the
 * web root, like admin.php's brute-force guard. Returns false when over limit. */
function optinThrottle(string $bucket, int $limit, int $windowSec): bool {
    $file = sys_get_temp_dir() . '/bsf-optin-throttle.json';
    $now = time();
    $all = is_readable($file) ? (json_decode((string)file_get_contents($file), true) ?: []) : [];
    $all = array_filter($all, 'is_array');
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

function optinIp(): string {
    foreach (['HTTP_CF_CONNECTING_IP', 'HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR'] as $k) {
        if (!empty($_SERVER[$k])) return trim(explode(',', (string)$_SERVER[$k])[0]);
    }
    return 'unknown';
}

/* -------------------------------------------------------------- schema -- */
/**
 * Bring a subscriber table up to double opt-in: 'pending' in the status enum,
 * a confirm_token + timestamps, and a unique key on the token. Idempotent, and
 * existing rows keep the status they already have (active stays active — this
 * upgrade must not wake 185 sleeping subscribers).
 */
function optinMigrate(PDO $db, string $table, string $statusDefault = 'pending'): void {
    $col = $db->query("SHOW COLUMNS FROM `$table` LIKE 'status'")->fetch(PDO::FETCH_ASSOC);
    if ($col && stripos((string)($col['Type'] ?? ''), "'pending'") === false) {
        $db->exec("ALTER TABLE `$table` MODIFY status ENUM('pending','active','unsubscribed')
                   NOT NULL DEFAULT '$statusDefault'");
    }
    foreach ([
        'confirm_token'   => "ADD COLUMN confirm_token CHAR(64) NULL AFTER unsubscribe_token",
        'confirm_sent_at' => "ADD COLUMN confirm_sent_at DATETIME NULL AFTER confirm_token",
        'confirmed_at'    => "ADD COLUMN confirmed_at DATETIME NULL AFTER confirm_sent_at",
    ] as $name => $ddl) {
        if (!$db->query("SHOW COLUMNS FROM `$table` LIKE " . $db->quote($name))->fetch()) {
            $db->exec("ALTER TABLE `$table` $ddl");
        }
    }
    $idx = $db->query("SHOW INDEX FROM `$table` WHERE Key_name='uq_confirm_token'")->fetch();
    if (!$idx) {
        $db->exec("ALTER TABLE `$table` ADD UNIQUE KEY uq_confirm_token (confirm_token)");
    }
}

/** True when this address is on the shared hard-bounce suppression list. */
function optinSuppressed(PDO $db, string $email): bool {
    try {
        $st = $db->prepare('SELECT 1 FROM newsletter_suppressions WHERE email=? LIMIT 1');
        $st->execute([$email]);
        return (bool)$st->fetchColumn();
    } catch (Throwable $e) {
        return false; // suppression table not created yet
    }
}

/** Their own click outranks an old bounce; a form submission does not. */
function optinClearSuppression(PDO $db, string $email): void {
    try {
        $db->prepare('DELETE FROM newsletter_suppressions WHERE email=?')->execute([$email]);
    } catch (Throwable $e) {
        // suppression table not created yet
    }
}

/* ---------------------------------------------------------------- email -- */
/**
 * Send the one confirmation message. $kind is 'brief' or 'monthly'; $context is
 * the region or state line shown under the intro (may be empty).
 */
function optinSendConfirm(string $kind, string $to, string $confirmUrl, string $unsubUrl,
                          string $context, string $lang): bool {
    if (!function_exists('bsfSmtpReady') || !bsfSmtpReady()) {
        error_log("Blue Seas $kind confirm: SMTP relay not configured; cannot send to $to");
        return false;
    }
    $t = optinStrings($lang);
    $k = $t[$kind] ?? $t['brief'];

    $from = bsfEnv('NEWSLETTER_FROM') ?: 'contact@blueseasfishing.com';
    $fromName = bsfEnv('NEWSLETTER_FROM_NAME') ?: 'Blue Seas Fishing';
    $postal = bsfEnv('NEWSLETTER_POSTAL');

    $lines = [$t['title'], '', $k['intro']];
    if ($context !== '') $lines[] = '   ' . $context;
    $lines[] = '';
    $lines[] = $t['button'] . ':';
    $lines[] = $confirmUrl;
    $lines[] = '';
    $lines[] = $t['ignore'];
    $lines[] = '';
    $lines[] = $t['source'];
    if ($postal !== '') $lines[] = $postal;
    $lines[] = 'Unsubscribe: ' . $unsubUrl;

    $headers = implode("\r\n", [
        'From: "' . str_replace('"', '', $fromName) . '" <' . $from . '>',
        'To: <' . $to . '>',
        'Reply-To: <' . $from . '>',
        'MIME-Version: 1.0',
        'Content-Type: text/plain; charset=UTF-8',
        'Content-Transfer-Encoding: 8bit',
        'List-Unsubscribe: <mailto:' . $from . '?subject=unsubscribe>, <' . $unsubUrl . '>',
        'X-BSF-Confirm: ' . $kind,
    ]);

    [$status, $err] = bsfSmtpSend($to, $k['subject'], $headers, implode("\r\n", $lines));
    if ($status < 200 || $status >= 300) {
        error_log("Blue Seas $kind confirm send failed for $to: $status $err");
        return false;
    }
    return true;
}
