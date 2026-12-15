#!/usr/bin/env node
/**
 * add-lang-switch.mjs
 *
 * Gives English pages the same language switcher their locale mirrors have.
 *
 * Background: tools/i18n/transform.mjs injects lang-switch.js into every page it
 * produces, but it only ever runs over *source* pages during a locale build. The
 * English content generators (species, states, destinations, monthly, records,
 * comparisons) emit whole pages from their own templates and run after the i18n
 * step, so every regenerated English page lost the switcher. The result was a
 * one-way door: a German reader on /de/species/red-snapper.html could switch to
 * English, but an English reader on /species/red-snapper.html had no way back.
 *
 * A switcher is only injected when ALL seven locale mirrors of the page exist on
 * disk. lang-switch.js works by blindly prefixing the current path with the
 * target locale, so on a page with no mirrors every entry in its menu would be a
 * 404. Pages without a full mirror set (404.html, gear-recommendations.html,
 * newsletter-issues/*) are deliberately left alone.
 *
 * Idempotent: pages already carrying lang-switch.js are skipped, so this is safe
 * to run on every monthly pipeline pass.
 *
 * Run:  node tools/add-lang-switch.mjs [--dry-run]
 */
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { LOCALES, SKIP_DIRS, SKIP_FILES, SKIP_PATTERN } from './i18n/config.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const DRY = process.argv.includes('--dry-run');

const TARGETS = LOCALES.filter((l) => l.code !== 'en').map((l) => l.code);
const MARKER = 'lang-switch.js';
const TAG = '  <script src="/assets/js/lang-switch.js?v=5" defer></script>';

// SKIP_FILES pages that DO have mirrors (built by mirror-auth.mjs) and deserve
// the switcher. Keep in sync with mirror-auth.mjs's PAGES list.
const ALL_MIRRORED_SKIP_OK = new Set([
  'login.html', 'premium.html', 'subscribe.html', 'members-area.html',
  'premium-success.html', 'trip-planner.html',
]);

function* walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name) || entry.name.startsWith('.')) continue;
      yield* walk(join(dir, entry.name));
    } else if (extname(entry.name) === '.html') {
      yield join(dir, entry.name);
    }
  }
}

// Locale output dirs are mirrors, never sources for this pass.
const LOCALE_DIRS = new Set(TARGETS);

let injected = 0, skippedHas = 0, skippedNoMirror = 0, skippedFile = 0;

for (const path of walk(ROOT)) {
  const rel = relative(ROOT, path).replace(/\\/g, '/');
  if (LOCALE_DIRS.has(rel.split('/')[0])) continue;
  // Skip excluded pages, except the auth/premium pages that DO have mirrors
  // (built by mirror-auth.mjs) - those deserve a switcher like any other page.
  const base = rel.split('/').pop();
  if ((SKIP_FILES.has(base) && !ALL_MIRRORED_SKIP_OK.has(base)) || SKIP_PATTERN.test(rel)) {
    skippedFile++; continue;
  }

  let html;
  try { html = readFileSync(path, 'utf8'); } catch { continue; }
  if (html.includes(MARKER)) { skippedHas++; continue; }

  // Every mirror must exist, or the switcher menu would offer 404s.
  const missing = TARGETS.filter((code) => !existsSync(join(ROOT, code, rel)));
  if (missing.length) { skippedNoMirror++; continue; }

  if (!html.includes('</body>')) { skippedNoMirror++; continue; }

  const out = html.replace(/<\/body>/i, `${TAG}\n</body>`);
  if (out === html) { skippedNoMirror++; continue; }
  if (!DRY) writeFileSync(path, out);
  injected++;
}

console.log(`lang-switch: injected=${injected} already-present=${skippedHas} ` +
  `no-mirror=${skippedNoMirror} skip-file=${skippedFile}${DRY ? '  (dry run)' : ''}`);
