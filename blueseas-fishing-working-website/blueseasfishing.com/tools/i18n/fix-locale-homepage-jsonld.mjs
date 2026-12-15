#!/usr/bin/env node
/**
 * fix-locale-homepage-jsonld.mjs
 *
 * The homepage JSON-LD carries prose that exists nowhere in the visible page:
 *   WebSite.description, WebApplication.description, the FAQPage
 *   Question.name / acceptedAnswer.text pairs.
 *
 * Because that text is not rendered, the mirror build's usual rule ("copy the
 * page's own translated field") has nothing to copy, so the locale homepages
 * kept the English strings inside their structured data while the visible page
 * was fully translated.
 *
 * The only in-language source for non-visible prose is the site's own
 * translation pipeline, which is what produced every other translated string on
 * the site. This tool routes exactly those English strings through
 * translateBatch (so they land in tools/i18n/cache/*.json and are reused
 * forever) and writes the result back. Nothing is hand-written.
 *
 * Keying, and why it matters for idempotency:
 *   The English homepage defines the set of prose fields, addressed by a
 *   structural path such as `0/@graph/2/description`. A locale leaf is only
 *   sent for translation when it is MISSING or still byte-equal to the English
 *   leaf at that same path. So a second run finds translated text and does
 *   nothing - it can never feed its own output back into the translator, which
 *   would silently reword correct translations on every run.
 *
 * Safety:
 *   - a locale value is only written when it differs from the English string
 *     AND does not still look English (the pipeline can echo the source back
 *     when the MT endpoint is unhappy; writing that would be a no-op defect).
 *   - brand tokens and URLs are left alone by the shared protect() logic.
 *   - structural gaps (a locale block that simply does not exist) are reported,
 *     never invented.
 *
 * Run: node tools/i18n/fix-locale-homepage-jsonld.mjs [--dry-run]
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { TARGETS } from './config.mjs';
import { loadCache, saveCache, translateBatch } from './mt.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const DRY = process.argv.includes('--dry-run');

const LD = /(<script[^>]+application\/ld\+json[^>]*>)([\s\S]*?)(<\/script>)/gi;
const NON_LATIN = new Set(['ru', 'el', 'ar']);

// Prose fields worth translating. @type/url/short enums are excluded: they are
// machine tokens, not language.
const FIELDS = new Set(['description', 'name', 'text']);

// Schema type names and the brand must stay verbatim in every language.
const TOKENS = /^(WebSite|Organization|FAQPage|Question|Answer|WebApplication|SearchAction|EntryPoint|ImageObject|EducationalApplication)$/;
const BRAND = /^(Blue\s*Seas(\s*Fishing)?|Blue Seas AI Fish Identifier)$/;

const ENGLISH_HINT = /\b(the|and|with|this|that|from|which|your|you|are|for|our|have|will|is|of|to)\b/gi;

/** Does this still read as English? Used to reject an MT echo. */
function looksEnglish(s, code) {
  if (!s) return true;
  if (NON_LATIN.has(code) && !/[\u0400-\u04ff\u0370-\u03ff\u0600-\u06ff]/.test(s)) {
    return true; // a Cyrillic/Greek/Arabic target with no such letters
  }
  return (s.match(ENGLISH_HINT) || []).length >= 3;
}

/** Is this string prose that a reader would see as language? */
function isProse(key, v) {
  if (!FIELDS.has(key) || typeof v !== 'string' || v.trim().length <= 2) return false;
  if (/^(https?:)?\/\//.test(v)) return false;
  if (TOKENS.test(v) || BRAND.test(v)) return false;
  if (v.startsWith('required name=')) return false;
  return true;
}

/** Flatten one block to path -> string leaves, so locales line up with English. */
function leavesOf(data, bi) {
  const out = new Map();
  const walk = (node, path) => {
    if (Array.isArray(node)) {
      node.forEach((v, i) => walk(v, `${path}/${i}`));
      return;
    }
    if (!node || typeof node !== 'object') return;
    for (const [k, v] of Object.entries(node)) {
      const p = `${path}/${k}`;
      if (typeof v === 'string') out.set(`${bi}${p}`, { path: p, key: k, value: v });
      else if (v && typeof v === 'object') walk(v, p);
    }
  };
  walk(data, '');
  return out;
}

/** Rebuild a block with a path -> new value map applied. */
function applyPaths(data, map) {
  let touched = false;
  const walk = (node, path) => {
    if (Array.isArray(node)) {
      node.forEach((v, i) => walk(v, `${path}/${i}`));
      return;
    }
    if (!node || typeof node !== 'object') return;
    for (const [k, v] of Object.entries(node)) {
      const p = `${path}/${k}`;
      if (typeof v === 'string') {
        if (map.has(p) && map.get(p) !== v) { node[k] = map.get(p); touched = true; }
      } else if (v && typeof v === 'object') {
        walk(v, p);
      }
    }
  };
  walk(data, '');
  return touched;
}

const parseBlocks = (html) => [...html.matchAll(LD)]
  .map((m) => {
    try { return { body: m[2], data: JSON.parse(m[2]) }; } catch { return null; }
  })
  .filter(Boolean);

// ---- English defines the field set -----------------------------------------
const enHtml = readFileSync(join(ROOT, 'index.html'), 'utf8');
const enBlocks = parseBlocks(enHtml);
const enProse = new Map();
for (const [bi, b] of enBlocks.entries()) {
  for (const [key, leaf] of leavesOf(b.data, bi)) {
    if (isProse(leaf.key, leaf.value)) enProse.set(key, leaf);
  }
}

const stats = { files: 0, written: 0, keptEnglish: 0, cached: 0, missing: 0 };
const problems = [];

for (const code of TARGETS.map((l) => l.code)) {
  const path = join(ROOT, code, 'index.html');
  let html;
  try { html = readFileSync(path, 'utf8'); } catch { continue; }

  const locBlocks = parseBlocks(html);
  const locProse = new Map();
  for (const [bi, b] of locBlocks.entries()) {
    for (const [key, leaf] of leavesOf(b.data, bi)) locProse.set(key, leaf.value);
  }

  // Which English prose leaves still need this locale's wording?
  const wanted = [];
  const pending = [];
  for (const [key, leaf] of enProse) {
    if (!locProse.has(key)) { stats.missing++; continue; }   // block absent: report only
    if (locProse.get(key) !== leaf.value) continue;          // already localised
    pending.push(leaf.path);
    if (!wanted.includes(leaf.value)) wanted.push(leaf.value);
  }
  if (!wanted.length) continue;

  const cache = loadCache(code);
  stats.cached += wanted.filter((s) => cache[`${code}\t${s}`] != null).length;
  const translations = await translateBatch(wanted, code, cache, null, {});
  saveCache(code, cache);

  // Reject anything that came back unchanged or still reading as English.
  const byEnglish = new Map();
  wanted.forEach((s, i) => {
    const t = translations[i];
    if (!t || t === s || looksEnglish(t, code)) {
      stats.keptEnglish++;
      if (problems.length < 12) problems.push([code, s, t]);
      return;
    }
    byEnglish.set(s, t);
  });

  // Build path -> new value for only the leaves that were queued.
  const perBlock = new Map();
  for (const [key, leaf] of enProse) {
    if (!pending.includes(leaf.path)) continue;
    const t = byEnglish.get(leaf.value);
    if (!t) continue;
    const bi = Number(key.split('/')[0]);
    if (!perBlock.has(bi)) perBlock.set(bi, new Map());
    perBlock.get(bi).set(leaf.path, t);
  }
  if (!perBlock.size) continue;

  // Rewrite by block index, so untouched blocks keep their exact bytes.
  let i = 0;
  const out = html.replace(LD, (whole, open, body, close) => {
    const bi = i++;
    const map = perBlock.get(bi);
    if (!map) return whole;
    let data;
    try { data = JSON.parse(body); } catch { return whole; }
    if (!applyPaths(data, map)) return whole;
    return open + JSON.stringify(data) + close;
  });

  if (out !== html) {
    stats.files++;
    stats.written += [...perBlock.values()].reduce((n, m) => n + m.size, 0);
    if (!DRY) writeFileSync(path, out);
  }
}

console.log(`homepage JSON-LD prose: ${Object.entries(stats).map(([k, v]) => `${k}=${v}`).join(' ')}${DRY ? '  (dry run)' : ''}`);
if (problems.length) {
  console.log('\nleft as English (echo or untranslatable):');
  for (const [code, s, t] of problems) {
    console.log(`  ${code}: ${JSON.stringify(s).slice(0, 70)} -> ${JSON.stringify(t).slice(0, 70)}`);
  }
}
