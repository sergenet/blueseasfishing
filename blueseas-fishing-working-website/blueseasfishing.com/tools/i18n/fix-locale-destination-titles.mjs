#!/usr/bin/env node
/**
 * fix-locale-destination-titles.mjs
 *
 * Repairs destination <title> / og:title / twitter:title values that came out of
 * the mirror build still in English.
 *
 * Destination titles are proper-noun heavy ("California/Baja Fishing: Species &
 * Hotspots") and the MT step sometimes echoes them straight back, so the mirror
 * ships an English title on an otherwise fully translated page. Measured
 * 2026-12-06: 7 Greek and 1 Russian destination mirror, out of 97 each.
 *
 * Nothing is machine translated and no place name is invented. The repair reuses
 * only text the page already shows in its own language, and the construction is
 * *validated against the locale's own already-correct pages* first:
 *
 *   Rule A (place first)   "<breadcrumb place> <verb><tail>"
 *        Greek's own dominant form: "Αλάσκα (Σίτκα/Όμηρος) Ψάρεμα: Είδη & Hotspots"
 *   Rule B (verb first)    "<verb> <h1 minus its guide head><tail>"
 *        Russian's own form: "Рыбалка в Бристольском заливе: виды и горячие точки"
 *        (the <h1> already carries the preposition and case)
 *
 * The verb and the ": species & hotspots" tail are the locale's most common
 * values, read off the locale's correct titles. For each locale the tool measures
 * how many existing correct titles each rule reproduces and uses the better one;
 * if neither reproduces at least MIN_MATCH titles it changes nothing and reports,
 * so a template change surfaces as a number rather than as bad grammar.
 *
 * Idempotent. Run:  node tools/i18n/fix-locale-destination-titles.mjs [--dry-run]
 */
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { LOCALES } from './config.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const DRY = process.argv.includes('--dry-run');
const TARGETS = LOCALES.filter((l) => l.code !== 'en').map((l) => l.code);
const NON_LATIN = new Set(['ru', 'el', 'ar']);
const MIN_MATCH = 3;

const TITLE = /<title[^>]*>([\s\S]*?)<\/title>/i;
const OGT = /(<meta[^>]+property="og:title"[^>]*content=")([^"]*)(")/i;
const TWT = /(<meta[^>]+name="twitter:title"[^>]*content=")([^"]*)(")/i;
const CRUMB = /<div[^>]*class="breadcrumbs"[^>]*>([\s\S]*?)<\/div>/i;
const H1 = /<h1[^>]*>([\s\S]*?)<\/h1>/i;

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };
const decode = (s) => s.replace(/&(#x?[0-9a-f]+|[a-z]+);/gi, (m, e) => {
  if (e[0] === '#') {
    const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return Number.isFinite(n) ? String.fromCodePoint(n) : m;
  }
  return ENTITIES[e.toLowerCase()] ?? m;
});
const enc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const text = (s) => decode(s.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
const squash = (s) => s.replace(/\s+/g, ' ').trim();

const BRAND = /\s*(?:[|\u2014\u2013-]\s*)?(?:Blue\s*Seas\s*Fishing|Blue\s*Seas|BlueSeas\s*Fishing|BlueSeas)\s*$/i;

/** The "guide" head noun of an h1, per locale: what rule B replaces with the
 *  locale's fishing verb. Only the part before the place phrase. */
const H1_HEADS = {
  el: ['Οδηγός ψαρέματος', 'Οδηγός Αλιείας', 'Οδηγός αλιείας'],
  ru: ['Путеводитель по рыбалке', 'Рыболовный гид', 'Гид по рыбалке'],
};

const SCRIPT = {
  el: /[\u0370-\u03ff]/, ru: /[\u0400-\u04ff]/, ar: /[\u0600-\u06ff]/,
};

const ENGLISH = /(Fishing Guide|Fishing Profile|Species\s*(?:&|and)\s*Hotspots|Fishing: Species|Fishing Seasons|Identification (?:&|and)|Species Guides)/i;
const latinRatio = (s) => {
  const letters = [...s].filter((c) => /\p{L}/u.test(c));
  if (!letters.length) return 0;
  return letters.filter((c) => /[A-Za-z\u00C0-\u024F]/.test(c)).length / letters.length;
};

/** Is this title already in the locale's own language? */
function localised(value, code) {
  const v = decode(value).trim();
  if (!v) return false;
  if (SCRIPT[code]) return SCRIPT[code].test(v);
  return !ENGLISH.test(v);
}

const crumbsOf = (html) => {
  const m = html.match(CRUMB);
  return m ? m[1].split(/\s+\/\s+/).map(text).filter(Boolean) : [];
};
const h1Of = (html) => { const m = html.match(H1); return m ? text(m[1]) : ''; };
const titleOf = (html) => { const m = html.match(TITLE); return m ? text(m[1]) : ''; };

const verbAndTail = (title) => {
  const bare = title.replace(BRAND, '').trim();
  const i = bare.lastIndexOf(':');
  if (i < 0) return null;
  // Some locales (fr) put a space before the colon, so take the last non-empty
  // word before it and keep the original spacing in the tail.
  const head = bare.slice(0, i).replace(/\s+$/, '');
  const m = head.match(/(\S+)$/);
  if (!m) return null;
  const verb = m[1];
  const tail = bare.slice(head.length);
  return { verb, tail };
};

function stripHead(h1, code) {
  const heads = (H1_HEADS[code] || []).slice().sort((a, b) => b.length - a.length);
  for (const h of heads) if (h1.startsWith(h)) return h1.slice(h.length).trim();
  return '';
}

const stats = { files: 0, titles: 0, og: 0, tw: 0, unresolved: [] };

for (const code of TARGETS) {
  const dir = join(ROOT, code, 'destinations');
  let names;
  try { names = readdirSync(dir).filter((n) => n.endsWith('.html')); } catch { continue; }

  const pages = names.map((name) => {
    const html = readFileSync(join(dir, name), 'utf8');
    return { name, html, title: titleOf(html), h1: h1Of(html), crumbs: crumbsOf(html) };
  });
  if (!pages.length) continue;

  // Only locales that actually have an English title need a rule at all.
  const broken = pages.filter((p) => p.title && !localised(p.title, code));
  if (!broken.length) continue;

  // Learn this locale's verb + tail from titles that are already localised.
  const forms = new Map();
  for (const p of pages) {
    if (!p.title || !localised(p.title, code)) continue;
    const vt = verbAndTail(p.title);
    if (!vt) continue;
    const key = `${vt.verb}\u0000${vt.tail}`;
    forms.set(key, (forms.get(key) || 0) + 1);
  }
  if (!forms.size) {
    stats.unresolved.push(`${code}: no localised destination title to learn from`);
    continue;
  }
  const [bestForm, bestCount] = [...forms.entries()].sort((a, b) => b[1] - a[1])[0];
  const [learnedVerb, learnedTail] = bestForm.split('\u0000');
  const build = (rule, p, verb = learnedVerb, tail = learnedTail) => {
    if (rule === 'A') {
      const place = p.crumbs[p.crumbs.length - 1];
      if (!place || !localised(place, code)) return null;
      return squash(`${place} ${verb}${tail}`);
    }
    const rest = stripHead(p.h1, code);
    if (!rest || !localised(rest, code)) return null;
    return squash(`${verb} ${rest}${tail}`);
  };

  const good = pages.filter((p) => p.title && localised(p.title, code));
  const score = { A: 0, B: 0 };
  const tried = { A: 0, B: 0 };
  for (const p of good) {
    for (const rule of ['A', 'B']) {
      const cand = build(rule, p);
      if (!cand) continue;
      tried[rule]++;
      if (cand === squash(p.title.replace(BRAND, ''))) score[rule]++;
    }
  }
  const rule = score.B > score.A ? 'B' : 'A';
  const matched = score[rule];
  if (matched < MIN_MATCH) {
    stats.unresolved.push(`${code}: best rule reproduces only ${matched}/${tried[rule]} `
      + `titles (A=${score.A}, B=${score.B}, ${bestCount}x "${learnedVerb}${learnedTail}"); `
      + 'left unchanged');
    continue;
  }
  console.log(`${code}: rule ${rule} reproduces ${matched}/${tried[rule]} existing titles `
    + `(A=${score.A}, B=${score.B}); verb="${learnedVerb}" tail="${learnedTail}"`);

  for (const p of pages) {
    if (!p.title || localised(p.title, code)) continue;
    const next = build(rule, p);
    if (!next) {
      stats.unresolved.push(`${code}/destinations/${p.name}: no localised source for the place`);
      continue;
    }
    const brand = (p.title.match(BRAND)?.[0] || '').trim();
    const finalTitle = brand ? `${next} ${brand}` : next;

    let changed = 1;
    let out = p.html.replace(TITLE, () => `<title>${enc(finalTitle)}</title>`);
    out = out.replace(OGT, (m, pre, val, post) => {
      if (localised(val, code)) return m;
      changed++; stats.og++;
      return pre + enc(finalTitle) + post;
    });
    out = out.replace(TWT, (m, pre, val, post) => {
      if (localised(val, code)) return m;
      changed++; stats.tw++;
      return pre + enc(finalTitle) + post;
    });
    if (!changed) continue;
    stats.files++; stats.titles++;
    console.log(`   ${p.name}\n      ${squash(p.title)}\n   -> ${finalTitle}`);
    if (!DRY) writeFileSync(join(dir, p.name), out);
  }
}

console.log(`locale destination titles: files=${stats.files} titles=${stats.titles} `
  + `og=${stats.og} tw=${stats.tw} unresolved=${stats.unresolved.length}`
  + `${DRY ? '  (dry run)' : ''}`);
for (const r of stats.unresolved) console.log(`  ! ${r}`);
