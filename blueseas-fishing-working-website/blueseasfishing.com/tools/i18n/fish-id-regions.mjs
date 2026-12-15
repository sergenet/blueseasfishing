// tools/i18n/fish-id-regions.mjs — build the fish-ID card's hotspot fallback.
//
// WHY
//   computeRegions() in the app falls back to genericHotspots(), whose phrases are
//   English habitat jargon ("Weedlines & docks", "Tailwaters below dams"). That is
//   user-visible on every non-English page for fishes whose locale pack row has no
//   `regions` — 27-56 rows per locale, i.e. the card shows English hotspots in the
//   middle of an otherwise translated result.
//
//   Those same fishes do have a hotspot list on that locale's own species page
//   ("Wo man … fangen kann", "Γде ловить …", "أين تصطاد …"), already in-language
//   because the site translated it. This harvests exactly that wording, so the
//   fallback is the site's own text rather than a new translation.
//
// OUTPUT
//   tools/i18n/fish-id-regions.json : { loc: { slug: [phrase, ...] } }
//   Only species where the APP needs a fallback are stored (i.e. the locale pack
//   row has no regions but the English row does), so the file stays small.
//
// Run:  node tools/i18n/fish-id-regions.mjs
// Then: node tools/i18n/localize-fish-id.mjs
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const LOCALES = ['es', 'fr', 'de', 'pt', 'ru', 'el', 'ar'];

const PACKS = [
  'species-db.js',
  'species-db.enriched.js',
  'species-db.enriched.world.js',
  'species-db.expanded.js',
  'species-db.expanded.worldwide.js',
  'species-db.regions.js',
  'species-db.images.js',
];

// "Where to catch …" headings are worded several ways even inside one locale
// ("Où pêcher", "Où trouver", "Où observer"; "أين تصطاد", "أين يمكن صيد"), so the
// section is located by shape: the h2 that is followed by a <ul> of place names,
// before the "by state" table. Falls back to the heading pattern below.
const HEADINGS = {
  en: /Where to catch/i,
  es: /Dónde (?:atrapar|pescar|encontrar)/i,
  fr: /Où (?:attraper|pêcher|trouver|observer)/i,
  de: /Wo (?:man|fängt|kann|findet)/i,
  pt: /Onde (?:pescar|encontrar)/i,
  ru: /Где (?:ловить|поймать|найти)/i,
  el: /Πού να (?:πιάσετε|βρείτε)/i,
  ar: /(?:أين (?:تصطاد|يمكن|يمكنك)|أماكن صيد)/i,
};

// Headings that mark a section which is NOT the hotspot list.
const NOT_HOTSPOTS = {
  en: /by state|seasons|identification|related|bait/i,
  es: /por estado|temporada|tallas|identificación|relacionad|cebo/i,
  fr: /par état|saison|taille|identification|apparenté|appât/i,
  de: /nach bundesstaat|saison|größe|identifiz|verwandt|köder/i,
  pt: /por estado|temporada|tamanho|identificação|relacionad|isca/i,
  ru: /по штат|сезон|размер|идентифик|родственн|приманк/i,
  el: /ανά πολιτεία|εποχή|μέγεθος|αναγνώρισ|σχετικ|δόλωμα/i,
  ar: /حسب الولاية|الموسم|الحجم|تحديد|ذات الصلة|الطعوم/i,
};

const toSlug = (s) => String(s || '').toLowerCase()
  .replace(/[()[\]]/g, '')
  .replace(/[^a-z0-9]+/g, '-')
  .replace(/^-+|-+$/g, '');

/** Load a locale's species packs and return { slug: row }. */
function loadPacks(loc) {
  const dir = loc === 'en' ? ROOT : join(ROOT, loc);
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

/** Hotspot phrases from the locale's published species page. */
function pageHotspots(loc, slug) {
  const file = join(ROOT, loc, 'species', `${slug}.html`);
  if (!existsSync(file)) return [];
  let html = readFileSync(file, 'utf8');
  html = html.replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, ' ');

  const head = HEADINGS[loc];
  const notHot = NOT_HOTSPOTS[loc];
  if (!head) return [];

  // Walk the h2s; take the first one whose wording looks like "where to catch"
  // and which is followed by a list of places.
  //
  // `listAfter` returns the <li> text of the first <ul> after a position.
  const listAfter = (pos) => {
    const ul = /<ul\b[^>]*>([\s\S]*?)<\/ul>/i.exec(html.slice(pos, pos + 2200));
    if (!ul) return [];
    const out = [];
    for (const li of ul[1].matchAll(/<li\b[^>]*>([\s\S]*?)<\/li>/gi)) {
      const item = li[1];
      // Items look like `Name` or `<a>Name</a> — sentence-long link annotation`.
      const anchor = /<a\b[^>]*>([\s\S]*?)<\/a>/i.exec(item);
      const raw = anchor ? anchor[1] : item.split(/<a\b|—|\u2014/)[0];
      const text = raw
        .replace(/<[^>]*>/g, ' ')
        .replace(/&amp;/g, '&')
        .replace(/&#8217;|&rsquo;/g, '\u2019')
        .replace(/&nbsp;/g, ' ')
        .replace(/\s+/g, ' ')
        .replace(/^[\s,;—–-]+|[\s,;—–-]+$/g, '');
      if (text && text.length <= 80) out.push(text);
    }
    return out;
  };

  let fallback = [];
  const h2 = /<h2\b[^>]*>([\s\S]*?)<\/h2>/gi;
  let m;
  while ((m = h2.exec(html))) {
    const text = m[1].replace(/<[^>]*>/g, '');
    const after = m.index + m[0].length;
    const list = listAfter(after);
    if (!list.length) continue;
    if (head.test(text)) return list;
    if (notHot.test(text)) continue;
    if (!fallback.length) fallback = list;
  }
  // No wording matched (a locale sometimes paraphrases the heading): use the
  // first list of place names that isn't a season/size/related-species section.
  return fallback;
}

function main() {
  const en = loadPacks('en');
  if (!Object.keys(en).length) throw new Error('could not load the English species packs');

  const result = {};
  const stats = [];

  for (const loc of LOCALES) {
    const packs = loadPacks(loc);
    const per = {};
    let gaps = 0;

    for (const [slug, enRow] of Object.entries(en)) {
      // Only fishes where the app would otherwise print an English hotspot list.
      if (!enRow || !enRow.regions) continue;
      const row = packs[slug];
      if (row && row.regions) continue;
      gaps++;
      const list = pageHotspots(loc, slug);
      if (list.length) per[slug] = list;
    }

    result[loc] = per;
    stats.push({ loc, gaps, filled: Object.keys(per).length });
    const pct = gaps ? Math.round((Object.keys(per).length / gaps) * 100) : 100;
    console.log(`  ${loc}: ${gaps} species need a fallback, ${Object.keys(per).length} filled (${pct}%)`);
  }

  const dest = join(HERE, 'fish-id-regions.json');
  writeFileSync(dest, JSON.stringify(result, null, 1) + '\n', 'utf8');

  const short = stats.filter((s) => s.filled < s.gaps);
  if (short.length) {
    console.log(`${short.length} locale(s) still have a gap; those keep the English fallback list.`);
  }
  console.log(`wrote ${dest}`);
  return { ok: true, stats };
}

main();
