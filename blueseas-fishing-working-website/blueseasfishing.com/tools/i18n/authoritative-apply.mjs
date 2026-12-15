// Authoritative species-name pass for the locale data packs.
//
// The MT pipeline echoes English when a word has no translation, and for
// species with no established local name it sometimes invents nonsense. This
// pass overwrites the display `name` of any species whose scientific name (or
// slug) has a verified local name in tools/i18n/authoritative-names.json.
// Species not in the table are left exactly as they are (usually English),
// which is the honest result: they have no established local name.
//
// Runs after localizePack(), so it wins over MT echoes on every rebuild.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const TABLE = JSON.parse(readFileSync(join(HERE, 'authoritative-names.json'), 'utf8'));

const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// Index of the first '{' before `idx` and the '{' that closes it, ignoring
// braces inside string literals.
function objectBounds(text, idx) {
  let start = -1;
  for (let j = idx; j >= 0; j--) {
    if (text[j] === '}') return null;
    if (text[j] === '{') { start = j; break; }
  }
  if (start < 0) return null;
  let depth = 0, quote = null, esc = false;
  for (let k = start; k < text.length; k++) {
    const c = text[k];
    if (quote) {
      if (esc) { esc = false; continue; }
      if (c === '\\') { esc = true; continue; }
      if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'") { quote = c; continue; }
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) return [start, k]; }
  }
  return null;
}

function jsString(s, quote) {
  return s.replace(/\\/g, '\\\\').split(quote).join('\\' + quote);
}

// Replace the name inside one object literal. Returns the new object text or
// null when there is no name field.
function replaceName(objectText, name) {
  const re = /(["']?)name\1\s*:\s*(["'])((?:\\.|(?!\2)[\s\S])*?)\2/;
  const m = objectText.match(re);
  if (!m) return null;
  const quote = m[2];
  if (m[3] === name) return objectText;
  const replaced = `${m[1]}name${m[1]}: ${quote}${jsString(name, quote)}${quote}`;
  return objectText.slice(0, m.index) + replaced + objectText.slice(m.index + m[0].length);
}

// Rewrite every object row whose `key` equals `value`.
function rewriteByKey(js, key, value, name) {
  let out = js;
  let from = 0;
  for (let guard = 0; guard < 20; guard++) {
    const re = new RegExp('(["\']?)' + escRe(key) + '\\1\\s*:\\s*(["\'])' + escRe(value) + '\\2', 'g');
    re.lastIndex = from;
    const m = re.exec(out);
    if (!m) break;
    const b = objectBounds(out, m.index);
    if (!b) { from = m.index + m[0].length; continue; }
    const obj = out.slice(b[0], b[1] + 1);
    const next = replaceName(obj, name);
    if (next == null) { from = b[1] + 1; continue; }
    if (next === obj) { from = b[1] + 1; continue; }
    out = out.slice(0, b[0]) + next + out.slice(b[1] + 1);
    from = b[0] + next.length;
  }
  return out;
}

export function applyAuthoritative(js, loc) {
  const table = TABLE[loc];
  if (!table) return js;
  let out = js;
  for (const [sci, info] of Object.entries(table)) {
    const name = info.name;
    out = rewriteByKey(out, 'sci', sci, name);
    if (info.slug) out = rewriteByKey(out, 'slug', info.slug, name);

    // tuple rows: ['Name', 'Sci'] / ['Name', 'Sci', 'slug']
    const tre = new RegExp(
      '(\\[\\s*)(["\'])((?:\\\\.|(?!\\2)[\\s\\S])*?)\\2(\\s*,\\s*)(["\'])' + escRe(sci) + '\\5',
      'g');
    out = out.replace(tre, (all, open, q1, oldName, mid, q2) => {
      if (oldName === name) return all;
      return `${open}${q1}${jsString(name, q1)}${q1}${mid}${q2}${sci}${q2}`;
    });
  }
  return out;
}
