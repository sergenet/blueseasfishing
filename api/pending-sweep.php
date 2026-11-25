<?php
/** pending-sweep.php — retire unconfirmed signups once their link is dead.
 *
 *  A signup that was never confirmed is inert: it is skipped by both senders and
 *  can never receive mail. Left alone it accumulates forever, which costs two
 *  things — the pending counter stops meaning "people mid-flow right now", and
 *  the health check's wave alert (a jump in pending) gets noisier every month
 *  until it is meaningless.
 *
 *  The confirmation link expires after 14 days (both signup endpoints refuse an
 *  older token), so an older row can never be completed: the only thing left to
 *  do with it is delete it. 14 days is exported as the default so the TTL and
 *  the sweep cannot drift apart silently.
 *
 *  Kept out of optin.php on purpose: newsletter-cron.php and weekly-brief-cron.php
 *  need the sweep but define bsfEnv() themselves, and including optin.php there
 *  would redeclare it. This file only touches the table it is given.
 */

const BSF_CONFIRM_TTL_DAYS = 14;

function bsfSweepTable(string $table): string {
    $allowed = ['newsletter_subscribers', 'weekly_brief_subscribers'];
    if (!in_array($table, $allowed, true)) {
        throw new InvalidArgumentException('pending-sweep: unknown table ' . $table);
    }
    return $table;
}

/**
 * Aggregate log of retirements. One row per sweep that removed something, not
 * one row per address: a retired signup never confirmed, so its address is
 * worthless and there is no reason to keep it (which is the point of retiring).
 * This is what lets the monthly report say "N retired" instead of the delete
 * being invisible.
 */
function bsfEnsureSweepLog(PDO $db): void {
    $db->exec("CREATE TABLE IF NOT EXISTS newsletter_signup_retirements (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        list_name VARCHAR(60) NOT NULL,
        retired INT UNSIGNED NOT NULL,
        retired_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        KEY ix_retired_at (retired_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
}

/**
 * Delete pending rows whose confirmation link has expired.
 * $table must be one of the two subscriber tables (never interpolated from input).
 * Returns the number of rows removed.
 */
function bsfExpirePending(PDO $db, string $table, int $days = BSF_CONFIRM_TTL_DAYS): int {
    $table = bsfSweepTable($table);
    $days = max(1, $days);
    $st = $db->prepare("DELETE FROM `$table`
                        WHERE status='pending'
                          AND confirm_sent_at IS NOT NULL
                          AND confirm_sent_at < NOW() - INTERVAL $days DAY");
    $st->execute();
    $n = $st->rowCount();
    if ($n > 0) {
        error_log("Blue Seas: retired $n unconfirmed signup(s) older than {$days}d from $table");
        try {
            bsfEnsureSweepLog($db);
            $db->prepare("INSERT INTO newsletter_signup_retirements (list_name, retired) VALUES (?, ?)")
               ->execute([$table, $n]);
        } catch (Throwable $e) {
            // The delete already happened; losing the count must not undo it.
            error_log('pending-sweep could not log retirement: ' . $e->getMessage());
        }
    }
    return $n;
}

/**
 * Forget sweep-log rows older than $days. Only aggregates live here, and the
 * monthly report reads 30 days while the watchdog reads 7, so a year is far more
 * history than anything asks for. Called on the cron ticks, never from a signup
 * request: pruning is housekeeping, not something a form submit should trigger.
 */
function bsfPruneSweepLog(PDO $db, int $days = 365): int {
    $days = max(1, $days);
    try {
        $st = $db->prepare("DELETE FROM newsletter_signup_retirements
                            WHERE retired_at < NOW() - INTERVAL $days DAY");
        $st->execute();
        return $st->rowCount();
    } catch (Throwable $e) {
        // Table not created yet: nothing to prune.
        return 0;
    }
}

/**
 * Daily retirement tallies for the last $days days, newest last, as a list of
 * ['d' => 'YYYY-MM-DD', 'n' => count]. Sparse: days with nothing retired are
 * left out, so a quiet month stays a two-element array instead of thirty zeros.
 * The weekly check turns this into a text bar chart.
 */
function bsfRetiredDaily(PDO $db, string $table, int $days = 30): array {
    $table = bsfSweepTable($table);
    $days = max(1, min(365, $days));
    try {
        $st = $db->prepare("SELECT DATE(retired_at) d, SUM(retired) n
                            FROM newsletter_signup_retirements
                            WHERE list_name = ?
                              AND retired_at > NOW() - INTERVAL $days DAY
                            GROUP BY d ORDER BY d ASC");
        $st->execute([$table]);
        $rows = [];
        foreach ($st->fetchAll() as $r) {
            $rows[] = ['d' => (string)$r['d'], 'n' => (int)$r['n']];
        }
        return $rows;
    } catch (Throwable $e) {
        // Log not created yet (nothing ever retired).
        return [];
    }
}

/** How many unconfirmed signups were retired in the last $days days. */
function bsfRetiredRecently(PDO $db, string $table, int $days = 30): int {
    $table = bsfSweepTable($table);
    $days = max(1, $days);
    try {
        $st = $db->prepare("SELECT COALESCE(SUM(retired), 0) FROM newsletter_signup_retirements
                            WHERE list_name = ?
                              AND retired_at > NOW() - INTERVAL $days DAY");
        $st->execute([$table]);
        return (int)$st->fetchColumn();
    } catch (Throwable $e) {
        // Log not created yet (nothing ever retired): report zero.
        return 0;
    }
}
