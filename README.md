# blueseasfishing

Blue Seas Fishing website workspace. The deployable site is
`blueseas-fishing-working-website/blueseasfishing.com`; everything else here is the
tooling that builds, translates and uploads it.

## Layout

| Path | What it is |
|---|---|
| `blueseas-fishing-working-website/blueseasfishing.com` | the site that gets deployed |
| `api/` | PHP API endpoints (subscribers, admin, forum) |
| `Assets/`, `Email/`, `logs/` | source assets, email templates, deploy logs |
| `internal-docs/` | project notes (Play Console progress, submissions) |
| `pre-multilang-backup/` | snapshot before the language rollout |
| `tools/` | page generators, i18n build, SEO verifiers |
| `_attic/` | retired scripts, backups, one-off bundles |
| `_api-inspect/` | scratch inspection output |
| `projects/` | **one folder per site/app — start at `projects/README.md`** |

## Deploy scripts

`deploy-site.py`, `deploy-zip.py`, `zip-deploy.py` and `deploy-dirs-zip.py` compute
the site path from their own location, so they must stay in this directory.
`deploy.py` holds the FTP credentials they share.

## Newsletter bounces

The monthly pipeline (`run-monthly.ps1`) runs `harvest-bounces.py` immediately
before it triggers the send. It reads the mailbox (INBOX and INBOX.Trash, where
the hosting rules file bounce notices) and pushes hard bounces to the server's
`newsletter_suppressions` table through
`api/newsletter-cron.php?action=suppress`, so those addresses are skipped from
then on by **both** senders: the monthly issue and the weekly bite brief (they
share the `newsletter_suppressions` table, keyed by email). Only permanent
failures (5.x.x) are suppressed: deferred notices (4.x.x) and out-of-office
replies are ignored, and confirming from either subscribe form again clears a
suppression (the click, not the form — see below).

`run-weekly.ps1` runs the same harvest first (`--days 30`). That is not
redundant: the mailbox does not keep notices for a month. The 148 notices from
the 2026-11-01 issue were still readable on 24 November and gone the next day,
so a monthly-only harvest can find nothing and re-mail every dead box.

The mailbox password is read from `BSF_MAIL_PASS` in the git-ignored `.env`
(`mail_creds.py` is only a fallback). To suppress a list by hand:
`python suppress-bounces.py <list.txt> --note "why"`; `python harvest-bounces.py
--dry-run -v` shows what a harvest would do; `python harvest-bounces.py
--self-test` checks the bounce parser offline.

A saved bounce list is only worth acting on if you know which of its addresses
are still on a list: `python audit-suppressions.py [list.txt]` answers that from
the database (active monthly, active brief, suppressed) and changes nothing.
Where the notices behind a list are already purged and no per-address status was
kept, an address that failed a real send and has shown no delivery evidence
since is suppressed rather than re-mailed; either subscribe form clears the row
again, and `?action=unsuppress` on the cron endpoint removes one by hand.

## Signups are double opt-in (both lists)

`api/brief-subscribe.php` (weekly brief) and `api/newsletter.php` (monthly
issue) both keep a three-state row: `pending` → `active` → `unsubscribed`, and
only `active` is ever mailed. A signup writes `pending` and mails one
confirmation link (14 days, localized to the page language); the row becomes
`active` only when that link is opened in the real mailbox. A filled-in form
therefore cannot put an address on either sending list — a scraped or purchased
list can only produce rows that never send — and the hard-bounce suppression is
cleared at that click, not at signup, so a bot cannot lift it either. Signing up
with an already-suppressed address records the row and sends nothing, since a
confirmation would only manufacture the bounce the list is there to stop.
Resends are rate-limited per address and per IP.

Both endpoints share `api/optin.php`: the confirmation wording and pages in all
seven translated languages (plus English), the schema upgrade that adds
`pending`/`confirm_token`/`confirmed_at` to a table that predates it, and the
throttle. Adding a third list should reuse it rather than copy it. Existing
active rows are never re-set to pending — an upgrade must not un-subscribe the
people already on the list.

Unconfirmed rows are retired after 14 days by `api/pending-sweep.php`: the
confirmation link expires at the same age, so an older row can never be
completed and only inflates the pending count the health check watches. The
sweep runs at the top of every signup request and on both cron ticks
(`run-monthly`, `run-weekly`), so it happens without anyone remembering to
clear the table. Each sweep that removes something is tallied in
`newsletter_signup_retirements` (counts only, never addresses); the crons prune
that log to a year, which is far more than the 30-day report or the 7-day
alert ever read.

## Reporting, health and rehearsals

Both senders report themselves. `send-report.py` emails delivered / failed (plus
newly suppressed, unconfirmed, retired and the live list counts for the monthly
issue) once a send finishes; `run-monthly.ps1` and `run-weekly.ps1` call it
automatically. A mail failure only warns, but a monthly report that finds the
send covered less than the sendable list exits 2, and `run-monthly` then finishes
with exit 1 and `MONTHLY RUN INCOMPLETE` — a half-delivered issue must not look
like a clean run in Task Scheduler. `health-check.py` runs weekly (task **BlueSeas Newsletter Health**,
Mon 07:30) and alerts only when something is wrong: the relay rejecting the
password, `send_mode` not `smtp`, the active subscriber count dropping 5% (and
at least 5 subscribers), a jump of 10+ unconfirmed signups since the last
healthy check, 10+ signups retired in the last 7 days at least double the
previous reading, or an issue in the last 45 days whose logged `unreached`
count is non-zero (a send the task abandoned without writing a report or an
exit code — the one partial-send case the report cannot catch). The unconfirmed one matters because double opt-in hides a bot
wave otherwise: the confirmed count stays flat while pending rows pile up, so
both cron status endpoints report `pending` and the check compares it run to
run. The retirement one catches the same wave two weeks later, when the expired
rows are swept — useful if the wave arrived while the check was failing, or as a
slow trickle that never crossed the per-run jump. Its baseline lives in
`.health-state.json`, which is git-ignored; `--reset` re-baselines deliberately.
Nothing in a pending row can be mailed, so the alert is about the form being
hammered, not about list damage.

The same numbers are on `/admin` (suppressed, sendable, unconfirmed, retired,
plus an issue-history table of delivered / failed / not-reached / retired per
send, each with a per-day retirement sparkline; not-reached is the send's
shortfall, shown in amber when non-zero, so a partial send is visible there too) and, as an aggregate block refreshed by the
daily sync, on the control room dashboard — where a block older than a day is
labelled STALE rather than passed off as current. The weekly alert email and
the monthly send report both carry a 30-day retirement strip (one ASCII column
per day, so a burst is a spike in the line rather than a number); the alert
lists only counters that moved since the last healthy check and links to
`/admin` for drops and retirement spikes, and the daily traffic digest mentions
the list only when its block is stale or unconfirmed signups are waiting. Both
reports show attempted (delivered + failed) against sendable, so a send that
stopped early shows a `PARTIAL SEND` shortfall instead of looking complete. The
control room's web root is world-readable, so that block carries counts only —
never an address.

`run-monthly.ps1 -Rehearse` exercises the bounce harvest and the report without
building content, deploying, or mailing anyone, so the pre-send path can be
tested any time.

## Hosting inodes (Namecheap backup limit)

Namecheap stops keeping a reserved backup of the account at 200,000 inodes (one per
file *and* per directory). `python scan-inodes.py --fresh` walks the account over FTP
and says where they are. Last measured 2026-11-25: **10,488 inodes (284 MB) visible**,
of which the seven translation trees are ~8,100 — i.e. the website is ~7% of the
account and **cannot** move that warning. The other ~138,000 sit outside this login
(`mail/`, other docroots, cPanel internals), so the answer has to come from cPanel's
**Files → File Usage** or a shell `du --inodes` on the account.

`LIST -R` silently truncates at 10,000 entries, which is why the scanner lists each
top-level folder separately; a single whole-account listing looks complete while
quietly stopping at exactly 10,000.

## Where the other sites live

Garden with Serge, TimerHaven, NexusCut, NewGiftsAndGadgets and LA Senior Services
each keep their own folder outside this workspace; `projects/` links to all of them,
and cross-site audit/planning documents are in `projects/_shared/`.
