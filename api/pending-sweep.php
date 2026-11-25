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

/**
 * Delete pending rows whose confirmation link has expired.
 * $table must be one of the two subscriber tables (never interpolated from input).
 * Returns the number of rows removed.
 */
function bsfExpirePending(PDO $db, string $table, int $days = BSF_CONFIRM_TTL_DAYS): int {
    $allowed = ['newsletter_subscribers', 'weekly_brief_subscribers'];
    if (!in_array($table, $allowed, true)) {
        throw new InvalidArgumentException('bsfExpirePending: unknown table ' . $table);
    }
    $days = max(1, $days);
    $st = $db->prepare("DELETE FROM `$table`
                        WHERE status='pending'
                          AND confirm_sent_at IS NOT NULL
                          AND confirm_sent_at < NOW() - INTERVAL $days DAY");
    $st->execute();
    $n = $st->rowCount();
    if ($n > 0) {
        error_log("Blue Seas: retired $n unconfirmed signup(s) older than {$days}d from $table");
    }
    return $n;
}
