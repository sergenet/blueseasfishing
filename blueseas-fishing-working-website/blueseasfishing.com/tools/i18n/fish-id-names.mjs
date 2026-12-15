// tools/i18n/fish-id-names.mjs — build the fish-ID card's species-name overrides.
//
// WHY
//   The fish-ID card prints the species name from the locale's own species pack
//   (species-db*.js). Some rows in those packs still carry the ENGLISH name.
//   That is invisible on es/fr/de/pt (Latin script is normal there) but
//   unambiguous noise on the Greek, Russian and Arabic pages — a card reading
//   "Largemouth Bass" inside an otherwise Greek result.
//
//   Each locale already publishes a species page per fish, and that page's
//   breadcrumb names the fish in the page's own language. This harvests that
//   name ONLY where the pack name is Latin-script and the page name is written
//   entirely in the locale's own script — i.e. where the defect cannot be a
//   false positive. No translation is invented: the value is verbatim page text.
//
//   Partially-Latin page names ("Σολομός Sockeye") are deliberately skipped:
//   they still contain English, so substituting them would swap one defect for
//   another. Those stay in the site-wide pack-name report instead.
//
// OUTPUT
//   tools/i18n/fish-id-names.json : { loc: { slug: name } }
//
// Run:  node tools/i18n/fish-id-names.mjs
// Then: node tools/i18n/localize-fish-id.mjs
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');

const PACKS = [
  'species-db.js',
  'species-db.enriched.js',
  'species-db.enriched.world.js',
  'species-db.expanded.js',
  'species-db.expanded.worldwide.js',
  'species-db.regions.js',
  'species-db.images.js',
];

// Only scripts that cannot legitimately appear in a species name on that site.
// es/fr/de/pt are excluded: Latin letters are correct there, so the rule cannot
// tell an English name from a borrowed one.
const SCRIPT = {
  ru: /[\u0400-\u04FF]/,
  el: /[\u0370-\u03FF\u1F00-\u1FFF]/,
  ar: /[\u0600-\u06FF\u0750-\u077F]/,
};
const LATIN = /[A-Za-z]/;

// Verified local names (Wikipedia article titles per species). These win over
// page-harvested wording, and a name in garbled-names.json is never published.
const AUTH = JSON.parse(readFileSync(join(HERE, 'authoritative-names.json'), 'utf8'));
const GARBLED = new Set(JSON.parse(readFileSync(join(HERE, 'garbled-names.json'), 'utf8')));

const toSlug = (s) => String(s || '').toLowerCase()
  .replace(/[()[\]]/g, '')
  .replace(/[^a-z0-9]+/g, '-')
  .replace(/^-+|-+$/g, '');

function loadPacks(loc) {
  const dir = join(ROOT, loc);
  const sandbox = { window: {}, console: { log() {} } };
  sandbox.globalThis = sandbox.window;
  const ctx = vm.createContext(sandbox);
  for (const pack of PACKS) {
    const file = join(dir, pack);
    if (!existsSync(file)) continue;
    try {
      vm.runInContext(readFileSync(file, 'utf8'), ctx, { filename: file, timeout: 10000 });
    } catch { /* packs contain a few mistranslated guards; harmless */ }
  }
  const rows = sandbox.window.SPECIES_DB || [];
  const bySlug = {};
  for (const r of rows) {
    if (!r) continue;
    const slug = r.slug || toSlug(r.name || r.species);
    if (slug && !bySlug[slug]) bySlug[slug] = r;
  }
  return bySlug;
}

/** The fish's name as this locale's own species page prints it (breadcrumb leaf). */
function pageName(loc, slug) {
  const file = join(ROOT, loc, 'species', `${slug}.html`);
  if (!existsSync(file)) return '';
  const html = readFileSync(file, 'utf8').replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, ' ');
  const m = /<div[^>]*class="breadcrumbs"[^>]*>([\s\S]*?)<\/div>/i.exec(html);
  if (!m) return '';
  // Drop every breadcrumb link, keep the trailing plain-text leaf.
  const seg = m[1];
  let last = 0;
  for (const a of seg.matchAll(/<a\b[^>]*>[\s\S]*?<\/a>/gi)) last = a.index + a[0].length;
  return seg.slice(last)
    .replace(/<[^>]*>/g, ' ')
    .replace(/&#8217;|&rsquo;/g, '\u2019')
    .replace(/&amp;/g, '&')
    .replace(/&nbsp;/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[\s/,;—–-]+|[\s/,;—–-]+$/g, '');
}

function main() {
  const result = {};
  for (const [loc, rx] of Object.entries(SCRIPT)) {
    const packs = loadPacks(loc);
    const per = {};
    let latin = 0;
    let partial = 0;
    for (const [slug, row] of Object.entries(packs)) {
      const name = String(row.name || '');
      if (!name || rx.test(name) || !LATIN.test(name)) continue;  // already localized
      latin++;
      const pn = pageName(loc, slug);
      if (!pn) continue;
      if (GARBLED.has(pn)) continue;                              // known machine nonsense
      if (LATIN.test(pn)) { partial++; continue; }                // page name still half-English
      if (!rx.test(pn)) continue;                                 // page name is not in this script
      per[slug] = pn;
    }
    // Verified names override page-harvested wording (and cover species whose
    // pack name is already localized, so an override is not lost on rebuild).
    for (const info of Object.values(AUTH[loc] || {})) {
      if (info.slug) per[info.slug] = info.name;
    }
    result[loc] = per;
    console.log(`  ${loc}: ${latin} Latin-script pack names -> ${Object.keys(per).length} overridden`
      + (partial ? `, ${partial} skipped (page name still contains Latin)` : ''));
  }

  const dest = join(HERE, 'fish-id-names.json');
  writeFileSync(dest, JSON.stringify(result, null, 1) + '\n', 'utf8');
  console.log(`wrote ${dest}`);
}

main();
