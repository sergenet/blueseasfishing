#!/usr/bin/env node
/**
 * fix-locale-social.mjs
 *
 * Keeps locale mirrors' social-card titles in their own language.
 *
 * The mirror build translates <title>, the visible copy and <meta
 * name="description">, but a locale page can still end up advertising an English
 * card: when an English page is regenerated with new wording its mirror keeps the
 * OLD English og:title / twitter:title, which no longer matches anything and so
 * slips past tools/i18n/fix-locale-descriptions.py and tools/fix-social-tags.py.
 * Measured 2026-12-06: 3,854 species and 1,098 state mirrors were sharing an
 * English social title under a correctly translated heading, so a shared link
 * previewed in English.
 *
 * Repair rule, deliberately conservative:
 *   replace og:title / twitter:title with THIS page's own <title> - already
 *   translated and human-quality - but only when the current value still reads
 *   as English and the page's <title> does not. Nothing is translated here.
 *
 * og:image:alt mirrors the page's <h1>, not its <title> (measured on English
 * pages: 493 alt==h1, and a destination alt is the bare place name). So that
 * field is repaired from THIS page's own <h1> when the alt still reads English.
 * A bare proper noun like "Bahamas" is a legitimate alt on any locale and is
 * left alone.
 *
 * Idempotent. Run:  node tools/i18n/fix-locale-social.mjs [--dry-run]
 */
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { LOCALES } from './config.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const DRY = process.argv.includes('--dry-run');
const TARGETS = LOCALES.filter((l) => l.code !== 'en').map((l) => l.code);
const RTL = new Set(['ar']);
const NON_LATIN = new Set(['ru', 'el', 'ar']);

const SKIP_DIRS = new Set(['node_modules', 'tools', 'api', 'config', 'includes',
  'assets', 'images', 'icons', 'newsletter-issues', 'ios-project', 'android-project']);

// Template phrases a translation never leaves in English.
const ENGLISH_PHRASE = /(Fishing Guide|Fishing Profile|Fishing Checklist|Fishing Tips|Species Guides|Identification &amp;|Identification &|How to Identify|World Record vs|Species Database|Species A[-–—]Z|Fishing Destinations|Fishing Seasons|Fishing: Species|Species &amp; Hotspots|Species & Hotspots|Fish Identification|What'?s biting)/i;
const BRAND = /Blue\s*Seas\s*Fishing|Blue\s*Seas|BlueSeasFishing|BlueSeas/gi;

const TITLE = /<title[^>]*>([\s\S]*?)<\/title>/i;
const H1 = /<h1[^>]*>([\s\S]*?)<\/h1>/i;
const OG = /(<meta[^>]+property="og:title"[^>]*content=")([^"]*)(")/i;
const TW = /(<meta[^>]+name="twitter:title"[^>]*content=")([^"]*)(")/i;
const OG_ALT = /(<meta[^>]+property="og:image:alt"[^>]*content=")([^"]*)(")/i;

const latinRatio = (s) => {
  const letters = [...s].filter((c) => /\p{L}/u.test(c));
  if (!letters.length) return 0;
  const latin = letters.filter((c) => /[A-Za-z\u00C0-\u024F]/.test(c)).length;
  return latin / letters.length;
};

function readsEnglish(value, code) {
  if (!value) return false;
  if (!BRAND.test(value)) { /* keep regex state clean */ }
  BRAND.lastIndex = 0;
  const bare = value.replace(BRAND, '').replace(/^[\s|—:-]+|[\s|—:-]+$/g, '');
  if (!bare) return false;                    // brand-only, legitimately shared
  BRAND.lastIndex = 0;
  if (ENGLISH_PHRASE.test(value)) return true;
  if (NON_LATIN.has(code) && latinRatio(value) > 0.9 && bare.split(/\s+/).length > 1) return true;
  return false;
}

const plain = (s) => s.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();

function* walk(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory()) {
      if (SKIP_DIRS.has(e.name) || e.name.startsWith('.')) continue;
      yield* walk(join(dir, e.name));
    } else if (extname(e.name) === '.html') {
      yield join(dir, e.name);
    }
  }
}

const stats = { ogTitle: 0, twTitle: 0, ogAlt: 0, files: 0, skippedNoTitle: 0 };

for (const code of TARGETS) {
  const base = join(ROOT, code);
  let entries;
  try { entries = [...walk(base)]; } catch { continue; }

  for (const path of entries) {
    const html = readFileSync(path, 'utf8');
    const tm = html.match(TITLE);
    const ownTitle = tm ? plain(tm[1]) : '';
    if (!ownTitle) { stats.skippedNoTitle++; continue; }

    const ownIsEnglish = readsEnglish(ownTitle, code);
    let out = html;
    let changed = 0;

    const fixTitleField = (rx, key) => {
      out = out.replace(rx, (m, pre, val, post) => {
        if (val === ownTitle) return m;
        if (!readsEnglish(val, code)) return m;
        // Only safe when our replacement source is itself translated.
        if (ownIsEnglish) return m;
        stats[key] += 1;
        changed += 1;
        return pre + ownTitle + post;
      });
    };

    fixTitleField(OG, 'ogTitle');
    fixTitleField(TW, 'twTitle');

    // og:image:alt mirrors the page's <h1>: replace it with this page's own
    // translated <h1> when the alt still reads English. A bare place name has
    // no English signal, so it is never touched.
    const hm = html.match(H1);
    const ownH1 = hm ? plain(hm[1]) : '';
    out = out.replace(OG_ALT, (m, pre, val, post) => {
      if (val === ownTitle || !ownH1 || val === ownH1) return m;
      if (readsEnglish(ownH1, code)) return m;      // source not translated
      // Bare proper nouns are legitimate: only rewrite when the alt either
      // repeats an English template phrase or is the (untranslated) English h1.
      const engPhrase = ENGLISH_PHRASE.test(val);
      if (!engPhrase) return m;
      stats.ogAlt += 1;
      changed += 1;
      return pre + ownH1.replace(/"/g, '&quot;') + post;
    });

    if (!changed) continue;
    stats.files += 1;
    if (!DRY) writeFileSync(path, out);
  }
}

console.log(`locale social titles: files=${stats.files} og:title=${stats.ogTitle} ` +
  `twitter:title=${stats.twTitle} og:image:alt=${stats.ogAlt} ` +
  `no-own-title=${stats.skippedNoTitle}${DRY ? '  (dry run)' : ''}`);
