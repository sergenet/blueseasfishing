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
replies are ignored, and submitting either subscribe form again clears a
suppression.

The mailbox password is read from `BSF_MAIL_PASS` in the git-ignored `.env`
(`mail_creds.py` is only a fallback). To suppress a list by hand:
`python suppress-bounces.py <list.txt>`; `python harvest-bounces.py --dry-run -v`
shows what a harvest would do; `python harvest-bounces.py --self-test` checks the
bounce parser offline.

## Reporting, health and rehearsals

Both senders report themselves. `send-report.py` emails delivered / failed (plus
newly suppressed and the live list counts for the monthly issue) once a send
finishes; `run-monthly.ps1` and `run-weekly.ps1` call it automatically and
non-fatally. `health-check.py` runs weekly (task **BlueSeas Newsletter Health**,
Mon 07:30) and alerts only when something is wrong: the relay rejecting the
password, `send_mode` not `smtp`, or the active subscriber count dropping 5% (and
at least 5 subscribers) since the last healthy check. Its baseline lives in
`.health-state.json`, which is git-ignored; `--reset` re-baselines deliberately.

`run-monthly.ps1 -Rehearse` exercises the bounce harvest and the report without
building content, deploying, or mailing anyone, so the pre-send path can be
tested any time.

## Where the other sites live

Garden with Serge, TimerHaven, NexusCut, NewGiftsAndGadgets and LA Senior Services
each keep their own folder outside this workspace; `projects/` links to all of them,
and cross-site audit/planning documents are in `projects/_shared/`.
