<?php
/** Blue Seas database configuration. Never put the password in this file. */

function bsfPrivateSettings(): array {
    $settings = [
        'host' => getenv('DB_HOST') ?: 'localhost',
        'name' => getenv('DB_NAME') ?: 'sergbcqk_blueseasfishing',
        'user' => getenv('DB_USER') ?: '',
        'password' => getenv('DB_PASS') ?: '',
    ];

    // cPanel's PHP handler may not expose custom environment variables.
    // This optional file lives one directory above the site's document root.
    $privateFile = dirname(__DIR__, 2) . '/.blueseasfishing-secrets.php';
    if (is_file($privateFile)) {
        $private = require $privateFile;
        if (is_array($private)) {
            foreach ($private as $key => $value) {
                if (is_string($key) && is_string($value)) $settings[$key] = $value;
            }
        }
    }

    return $settings;
}

/**
 * Columns added to newsletter_send_log after it shipped. The sender and the
 * admin dashboard both call this, so whichever touches the table first brings
 * it up to date; on a database that has never sent, the table does not exist
 * yet and the sender creates it.
 */
function bsfEnsureSendLogColumns(PDO $db): void {
    $columns = [
        'last_id' => "ALTER TABLE newsletter_send_log ADD COLUMN last_id BIGINT UNSIGNED NOT NULL DEFAULT 0 AFTER recipients",
        'failed'  => "ALTER TABLE newsletter_send_log ADD COLUMN failed INT UNSIGNED NOT NULL DEFAULT 0 AFTER recipients",
        /* Sendable addresses left past the cursor when the last batch ended:
         * a snapshot, not a running total, so it drops back to 0 on the batch
         * that finishes the issue. */
        'unreached' => "ALTER TABLE newsletter_send_log ADD COLUMN unreached INT UNSIGNED NOT NULL DEFAULT 0 AFTER failed",
    ];
    foreach ($columns as $col => $ddl) {
        try {
            if (!$db->query("SHOW COLUMNS FROM newsletter_send_log LIKE '$col'")->fetch()) {
                $db->exec($ddl);
            }
        } catch (Throwable $e) {
            /* no send log yet — nothing to migrate */
        }
    }
}

function bsfDbSettings(): array {
    $all = bsfPrivateSettings();
    return array_intersect_key($all, array_flip(['host', 'name', 'user', 'password']));
}

/**
 * Hard-bounce suppression table, shared by both newsletter senders (the
 * monthly issue and the weekly bite brief) and cleared by both subscribe
 * forms. Keyed by email alone: a mailbox that rejects mail is dead whichever
 * list it appears on. Created on demand so any entry point can rely on it,
 * in whatever order the crons happen to run.
 */
function bsfEnsureSuppressions(PDO $db): void {
    $db->exec("CREATE TABLE IF NOT EXISTS newsletter_suppressions (
        email VARCHAR(190) NOT NULL,
        reason VARCHAR(60) NOT NULL DEFAULT 'hard_bounce',
        note VARCHAR(255) NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (email)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
}

function bsfDb(): PDO {
    static $pdo = null;
    if ($pdo instanceof PDO) return $pdo;
    $settings = bsfDbSettings();
    if ($settings['user'] === '' || $settings['password'] === '') {
        throw new RuntimeException('Database credentials are not configured');
    }
    $pdo = new PDO(
        'mysql:host=' . $settings['host'] . ';dbname=' . $settings['name'] . ';charset=utf8mb4',
        $settings['user'],
        $settings['password'],
        [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,
        ]
    );
    return $pdo;
}
