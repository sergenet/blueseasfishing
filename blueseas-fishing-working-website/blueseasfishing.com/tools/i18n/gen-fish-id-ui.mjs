// tools/i18n/gen-fish-id-ui.mjs — build fish-id-ui.json for localize-fish-id.mjs.
//
// PROVENANCE, in priority order:
//   1. cache     — the site's OWN translation cache (tools/i18n/cache/*.json).
//                  Every entry there is a string the site published in English and
//                  translated with its own pipeline, so the fish-ID UI then reads
//                  word-for-word like the rest of that locale's site.
//   2. published — wording visible on that locale's own pages (species headings,
//                  gallery labels, trip-planner sections). Used where the cache has
//                  no complete row, so nothing is invented.
//   3. mt        — translateBatch, the same pipeline that produced the cache. Only
//                  used for the handful of whole-sentence templates that are new to
//                  the app. Whole clauses, never fragments: fragment MT is how you
//                  get "Kostenlose Ausweise" and `de` "left" -> "links".
//
// The result is written with a per-key, per-locale provenance tag so a reviewer
// can see exactly where each word came from.
//
// Run:  node tools/i18n/gen-fish-id-ui.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadCache, saveCache, translateBatch } from './mt.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const LOCALES = ['es', 'fr', 'de', 'pt', 'ru', 'el', 'ar'];

// loc:key pairs whose value legitimately equals the English wording, because the
// locale uses the same word (loanword or proper term). Anything not listed here
// that comes back identical to English is treated as a defect.
const ALLOW_ENGLISH = new Set([
  'de:hotspots',      // the published German heading is literally "Hotspots"
]);

// Locales written in a non-Latin script: a surviving English word run there is
// unambiguously untranslated, unlike es/fr/de/pt where loanwords are normal.
const NON_LATIN = /^(?:ru|el|ar)$/;

/**
 * The longest multi-word run of `value` that also occurs verbatim in `english`.
 * Used to catch phrases MT only half-translated. Single words are ignored: they
 * are usually borrowed terms ("Premium", "Hotspot") the locale legitimately uses.
 */
function englishRunIn(value, english) {
  const en = String(english).toLowerCase();
  const words = String(value).match(/[A-Za-z][A-Za-z'’-]*/g) || [];
  if (words.length < 2) return '';
  const found = [];
  for (let span = words.length; span >= 2; span--) {
    for (let i = 0; i + span <= words.length; i++) {
      const phrase = words.slice(i, i + span).join(' ');
      if (en.includes(phrase.toLowerCase())) found.push(phrase);
    }
  }
  for (const f of found) {
    if (!found.some((g) => g !== f && g.toLowerCase().includes(f.toLowerCase()))) return f;
  }
  return '';
}

// English default of every key the app uses, and the cache key to look it up by.
// `null` means the app's string is new to this site -> MT (see MT_KEYS below).
const FROM_CACHE = {
  envFreshwater: 'Freshwater',
  envSaltwater: 'Saltwater',
  envBrackish: 'Brackish',
  selectedPrefix: 'Selected: ',
  errTitle: 'We couldn\u2019t identify that photo',
  errNetwork: 'Network error. Please try again.',
  gateTitle: 'You\u2019ve used all {n} free identifications for today',
  gateLogin: 'Log in \u2014 members get 5/day',
  gateTripPlans: 'multi-fish trip plans',
  unknownSpecies: 'Unknown species',
  noImagePreview: 'No image preview',
  submitted: 'Submitted',
  locationLabel: 'Location:',
  notesLabel: 'Notes:',
  reportDate: 'Report date:',
  chooseImage: 'Please choose an image first.',
  identifying: 'Identifying\u2026',
  identify: 'Identify',
  noMatch: 'No match. Try a clearer side-profile photo.',
  compareInDb: 'Compare in Database',
  seeSimilar: 'See similar',
  otherPossibilities: 'Other possibilities',
  lookalikeHint: '\u2014 lookalike species worth comparing',
  unknown: 'Unknown',
  inDatabase: 'In database',
  notInDb: 'Not in our DB (yet)',
  viewInDb: 'View in Species Database',
  seeSimilarInDb: 'See similar in Database',
  suggestSpecies: 'Suggest this species',
  noPreview: 'No preview',
  recommendedGear: 'Recommended Gear',
  affiliateNote: '\u2014 affiliate links support this site',
  likeTool: 'Like this tool?',
  goPremium: 'Go Premium',
  speciesLabel: 'Species',
  suggestSubject: 'Suggest species',
  identifyAnother: 'Identify Another',
  // cache key differs from the app label but is the same concept
  baitsLures: 'Baits and lures',
};

// New whole-sentence strings. MT is acceptable here because each is a complete
// clause with placeholders, which is exactly what the pipeline handles well.
const FROM_MT = {
  meterUnlimited: 'AI identifications: Unlimited \u2014 Premium member',
  meterFree: '{n} of {lim} free AI identifications left today',
  gateBody: 'Premium members can identify unlimited fish, plan multi-fish trips, and print hotspot maps \u2014 from {price}.',
  confidenceLabel: 'Confidence: {n}%',
  download: 'Download report',
  likeToolBody: 'Premium members can identify unlimited fish, plan multi-fish trips, and print hotspot maps.',
  analysis: 'Analysis',
  // The premium CTAs used to read "Go Premium \u2014 unlimited IDs". MT translated
  // only the tail and left the English lead-in on ru/el, and "IDs" in this
  // context came back as identity documents ("Ausweisdokumente",
  // "\u0438\u0434\u0435\u043d\u0442\u0438\u0444\u0438\u043a\u0430\u0442\u043e\u0440\u044b"). A whole sentence both
  // translates cleanly and says identification, not ID card.
  premiumUpgrade: 'Upgrade to Premium for unlimited identifications',
  gateCta: 'Upgrade to Premium for unlimited identifications',
};

// Wording that is visible on each locale's own published pages. Preferred over
// MT wherever it exists: these are the section headings the angler already reads
// elsewhere on the site, so the card matches them exactly.
const FROM_PUBLISHED = {
  hotspots: {
    es: 'Puntos calientes',
    fr: 'Spots',
    de: 'Hotspots',
    pt: 'Pontos quentes',
    ru: 'Места ловли',
    el: 'Καλύτερα σημεία',
    ar: 'أفضل المواقع',
  },
  // MT answers Arabic "Brackish" with the same words as "Saltwater"
  // (مياه مالحة), which made the two categories read identically. This is the
  // wording the site's own Arabic pages already use for brackish water
  // (e.g. /ar/states/alabama.html), so it is reused rather than invented.
  envBrackish: {
    ar: 'مياه قليلة الملوحة',
  },
};

function main() {
  const ui = {};
  const source = {};
  for (const loc of LOCALES) {
    ui[loc] = {};
    source[loc] = {};
  }

  // MT sometimes transliterates ASCII placeholders into the target script
  // (observed: ar "{n}" -> "{ن}"). Repair by number/order of appearance, so a
  // template keeps its variables and the app's TF() can still substitute.
  function restorePlaceholders(key, out, en) {
    const want = en.match(/\{\w+\}/g) || [];
    if (!want.length) return out;
    let res = out;
    if (want.every((p) => res.includes(p))) return res;
    // Collapse anything that looks like a brace-placeholder in the output, in
    // order, back onto the English variables.
    let i = 0;
    res = res.replace(/\{[^{}]{0,8}\}/g, (m) => (i < want.length ? want[i++] : m));
    // Any still-missing variable is appended in order rather than dropped.
    for (const p of want) if (!res.includes(p)) res = res + ' ' + p;
    void key;
    return res;
  }

  // MT occasionally answers in Arabic presentation forms (U+FEFB 'ﻻ' instead of
  // U+0644 U+0627). Those render but do not match the site's own published text,
  // so normalise to NFC before storing.
  function normalize(s) {
    return String(s).normalize('NFC');
  }

  // ---- 1. cache ------------------------------------------------------------
  const caches = {};
  for (const loc of LOCALES) caches[loc] = loadCache(loc);

  const missing = [];
  for (const [key, en] of Object.entries(FROM_CACHE)) {
    if (en == null) continue;                  // moved to FROM_MT
    for (const loc of LOCALES) {
      const v = caches[loc][`${loc}\t${en}`];
      if (v) {
        ui[loc][key] = normalize(v);
        source[loc][key] = 'cache';
      } else {
        missing.push(`${loc}:${key}`);
      }
    }
  }

  // ---- 2. published --------------------------------------------------------
  for (const [key, per] of Object.entries(FROM_PUBLISHED)) {
    for (const loc of LOCALES) {
      if (per[loc]) {
        ui[loc][key] = normalize(per[loc]);
        source[loc][key] = 'published';
      }
    }
  }

  // ---- 3. mt (async) -------------------------------------------------------
  const keys = Object.keys(FROM_MT);
  const strings = keys.map((k) => FROM_MT[k]);
  const results = {};
  for (const loc of LOCALES) {
    results[loc] = translateBatch(strings, loc, caches[loc], null, {})
      .then((out) => {
        keys.forEach((k, i) => {
          if (out[i]) {
            ui[loc][k] = normalize(restorePlaceholders(k, out[i], FROM_MT[k]));
            source[loc][k] = 'mt';
          }
        });
        saveCache(loc, caches[loc]);
      });
  }

  return Promise.all(Object.values(results)).then(() => {
    const report = { ok: true, missing: missing.slice(0, 40), missingCount: missing.length };
    const out = {
      _note: 'Generated by tools/i18n/gen-fish-id-ui.mjs. Do not hand-edit; see source[loc][key] for provenance.',
      ui,
      source,
    };
    writeFileSync(join(HERE, 'fish-id-ui.json'), JSON.stringify(out, null, 1) + '\n', 'utf8');

    // ---- verification -----------------------------------------------------
    const problems = [];

    // Key drift: every key the app asks for must exist in the dictionary, and
    // every dictionary key must be used. This is how `sciLabel` was caught.
    const appKeys = new Set();
    const appHtml = readFileSync(join(ROOT, 'fish-id.html'), 'utf8');
    for (const m of appHtml.matchAll(/\bT(?:F)?\('([A-Za-z0-9_]+)'\s*,/g)) appKeys.add(m[1]);
    const dictKeys = new Set([...Object.keys(FROM_CACHE), ...keys, ...Object.keys(FROM_PUBLISHED)]);
    for (const k of appKeys) if (!dictKeys.has(k)) problems.push(`app key not in dictionary: ${k}`);
    for (const k of dictKeys) if (!appKeys.has(k)) problems.push(`dictionary key unused by app: ${k}`);

    for (const loc of LOCALES) {
      for (const key of dictKeys) {
        const v = ui[loc][key];
        if (!v) { problems.push(`${loc}:${key} UNRESOLVED`); continue; }
        const en = FROM_CACHE[key] || FROM_MT[key] || key;
        // A handful of values are genuinely the same word in that language
        // (loanwords / proper terms); everything else must differ.
        if (v.trim() === String(en).trim() && !ALLOW_ENGLISH.has(`${loc}:${key}`)) {
          problems.push(`${loc}:${key} echoes English (${JSON.stringify(v)})`);
        }
        // PARTIAL echo: MT often translates only part of a phrase and leaves an
        // English run inside it — "Go Premium - unlimited IDs" became
        // "Go Premium - Απεριόριστα αναγνωριστικά" on the Greek page. The whole
        // -string test above cannot see that, so look for any 2+ word run of the
        // English source that survives verbatim. Only enforced where the locale's
        // own script is not Latin, where such a run is unambiguously English.
        if (NON_LATIN.test(loc)) {
          const run = englishRunIn(v, en);
          if (run && !ALLOW_ENGLISH.has(`${loc}:${key}`)) {
            problems.push(`${loc}:${key} keeps English fragment ${JSON.stringify(run)} in ${JSON.stringify(v)}`);
          }
        }
        if (v.normalize('NFC') !== v) problems.push(`${loc}:${key} is not NFC-normalized`);
      }
    }
    // placeholders must survive
    for (const loc of LOCALES) {
      for (const [key, en] of Object.entries(FROM_MT)) {
        const ph = (en.match(/\{\w+\}/g) || []);
        for (const p of ph) {
          if (!String(ui[loc][key] || '').includes(p)) {
            problems.push(`${loc}:${key} lost placeholder ${p} -> ${JSON.stringify(ui[loc][key])}`);
          }
        }
      }
    }
    const counts = { cache: 0, published: 0, mt: 0 };
    for (const loc of LOCALES) for (const k of Object.keys(source[loc])) counts[source[loc][k]]++;
    console.log(`wrote fish-id-ui.json  cache=${counts.cache} published=${counts.published} mt=${counts.mt}`);
    if (missing.length) console.log(`cache misses (${missing.length}): ${missing.join(', ')}`);
    if (problems.length) {
      console.log(`\n${problems.length} PROBLEM(S):`);
      for (const p of problems) console.log('  ' + p);
      report.ok = false;
    } else {
      console.log('verification: all keys resolved, no English echo, all placeholders intact');
    }
    return report;
  });
}

main().then((r) => { if (!r.ok) process.exit(1); });
