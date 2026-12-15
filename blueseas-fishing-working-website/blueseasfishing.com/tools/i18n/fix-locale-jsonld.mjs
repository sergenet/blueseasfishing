#!/usr/bin/env node
/**
 * fix-locale-jsonld.mjs
 *
 * Brings JSON-LD structured data on locale mirrors into line with the words the
 * page already shows in its own language.
 *
 * The mirror build translates visible copy but copies <script
 * type="application/ld+json"> blocks verbatim, so a German species-comparison
 * page showed a German breadcrumb and a German FAQ while its structured data
 * still said "Home / ID Guides" and answered in English. Google requires
 * structured data to describe what the page actually shows: a mismatch can cost
 * the rich result, and FAQ markup whose questions do not appear on the page is
 * ineligible.
 *
 * Every replacement is derived from the SAME page, so nothing is invented and
 * nothing new is machine translated. The English page is read only to learn
 * which visible element each field was generated from (the templates differ per
 * section, so this is per page, not global):
 *
 *   BreadcrumbList.itemListElement[].name -> visible .breadcrumbs text, position
 *   FAQPage.mainEntity[].name             -> visible <dl class="faq"> <dt>
 *   FAQPage....acceptedAnswer.text        -> the matching <dd>
 *   Article.headline                      -> this page's <h1>, or its <title>
 *                                            minus the brand - whichever the
 *                                            English source used
 *   Article.description                   -> this page's meta description (or
 *                                            og:description) if the English
 *                                            source used one
 *   inLanguage                            -> the locale code
 *
 * Anything it cannot pair confidently is left alone and counted, so a future
 * template change shows up as a number rather than as silent corruption.
 *
 * Never touched: @type/@context/@id, URLs, publisher, scientific names.
 *
 * Idempotent. Run:  node tools/i18n/fix-locale-jsonld.mjs [--dry-run]
 */
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { LOCALES } from './config.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const DRY = process.argv.includes('--dry-run');
const TARGETS = LOCALES.filter((l) => l.code !== 'en').map((l) => l.code);
const NON_LATIN = new Set(['ru', 'el', 'ar']);

const SKIP_DIRS = new Set(['node_modules', 'tools', 'api', 'config', 'includes',
  'assets', 'images', 'icons', 'newsletter-issues', 'ios-project', 'android-project']);

const LD = /(<script[^>]+application\/ld\+json[^>]*>)([\s\S]*?)(<\/script>)/gi;
const TITLE = /<title[^>]*>([\s\S]*?)<\/title>/i;
const H1 = /<h1[^>]*>([\s\S]*?)<\/h1>/i;
const DESC = /<meta[^>]+name="description"[^>]*content="([^"]*)"/i;
const OGD = /<meta[^>]+property="og:description"[^>]*content="([^"]*)"/i;
const OGD_TITLE = /<meta[^>]+property="og:title"[^>]*content="([^"]*)"/i;
const CRUMBS = /<div[^>]*class="breadcrumbs"[^>]*>([\s\S]*?)<\/div>/i;
const FAQ = /<dl[^>]*class="faq"[^>]*>([\s\S]*?)<\/dl>/i;

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };
const decode = (s) => s.replace(/&(#x?[0-9a-f]+|[a-z]+);/gi, (m, e) => {
  if (e[0] === '#') {
    const n = e[1] === 'x' || e[1] === 'X'
      ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return Number.isFinite(n) ? String.fromCodePoint(n) : m;
  }
  return ENTITIES[e.toLowerCase()] ?? m;
});
const text = (s) => decode(s.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();

/** Visible text of a page's body: scripts and styles removed, tags flattened. */
const visibleBody = (html) => text(
  html.replace(/<(script|style|template)[^>]*>[\s\S]*?<\/\1>/gi, ' '));

const BRAND = /\s*(?:[|\u2014\u2013-]\s*)?(?:Blue\s*Seas\s*Fishing|Blue\s*Seas|BlueSeas\s*Fishing|BlueSeas)\s*$/i;
const stripBrand = (s) => s.replace(BRAND, '').trim();

/** Visible text fields that a generator might have copied headline/description
 *  from. The template differs per section (species uses the <h1>, states use the
 *  full <title>, one tips page uses og:title without the brand), so the English
 *  page decides which candidate applies and the mirror reuses that same one. */
function candidates(html) {
  const pick = (rx, fn = text) => { const m = html.match(rx); return m ? fn(m[1]) : ''; };
  const title = pick(TITLE);
  const og = pick(OGD_TITLE);
  const ogBare = stripBrand(og);
  return {
    h1: pick(H1),
    title: stripBrand(title),
    titleFull: title,
    ogStripped: ogBare,
    ogFull: og,
    ogPrefix: ogBare.split(/\s*[:：]\s*/)[0],
    desc: pick(DESC),
    ogd: pick(OGD),
  };
}

// Exact matches first; ogPrefix last because it only applies where a generator
// deliberately shortened a colon-separated og:title into the headline (one
// comparison template). Verified against the English page, never assumed.
const CANDIDATE_ORDER = ['h1', 'ogStripped', 'title', 'ogFull', 'titleFull', 'ogPrefix'];

/** Visible breadcrumb labels, in order.
 *
 *  The markup is: <a>Home</a> / <a>ID guides</a> / Bluegill vs. green sunfish
 *  and often:  <a>Home</a> / <a>States</a> / <a>Alabama</a> Abril
 *  i.e. the LEAF label is appended straight after the last </a> with NO
 *  separator. Splitting the whole block on " / " merged that leaf into the last
 *  anchor ("Alabama Abril"), so the part count never matched the JSON-LD and
 *  every states/species/destination page was skipped. Walk the anchors instead
 *  and split only the text BETWEEN them, on the spaced separator - a label may
 *  contain an unspaced slash ("California/Baja"), which must survive intact.
 *
 *  Ambiguity: a trailing label may itself contain " / " ("Open ocean / drift
 *  lines"), in which case naive splitting yields one part too many. `target` is
 *  the number of ListItems the JSON-LD declares, which resolves it: if the split
 *  count is wrong by exactly the tail, keep the tail whole. */
function crumbsOf(html, target = 0) {
  const m = html.match(CRUMBS);
  if (!m) return [];
  const seg = m[1];
  const out = [];
  const push = (chunk) => {
    for (const part of chunk.split(/\s+\/\s+/)) {
      const t = text(part);
      if (t) out.push(t);
    }
  };
  const re = /<a\b[^>]*>([\s\S]*?)<\/a>/gi;
  let last = 0;
  let x;
  const tailParts = [];
  while ((x = re.exec(seg))) {
    push(seg.slice(last, x.index));      // separator + any bare label before it
    const label = text(x[1]);
    if (label) out.push(label);
    last = re.lastIndex;
  }
  const tail = seg.slice(last);
  for (const part of tail.split(/\s+\/\s+/)) {
    const t = text(part);
    if (t) tailParts.push(t);
  }
  if (target && out.length + tailParts.length !== target
      && out.length + 1 === target && tailParts.length > 1) {
    // The whole tail is one label that happens to contain " / ". Strip the
    // leading/trailing separator but keep the inner " / " intact.
    const whole = text(tail.replace(/^\s*\/\s*|\s*\/\s*$/g, ''));
    if (whole) out.push(whole);
  } else {
    out.push(...tailParts);
  }
  return out;
}

/** Visible breadcrumb labels paired with the URL each one links to, in order.
 *  Breadcrumb hrefs are locale-prefixed ("/de/states/") while the JSON-LD item
 *  URLs stay in English ("/states/"), so the caller compares the UNPREFIXED
 *  path. Returns [{ url, label }]. */
function crumbPairs(html) {
  const m = html.match(CRUMBS);
  if (!m) return [];
  const out = [];
  const re = /<a\b[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
  let x;
  while ((x = re.exec(m[1]))) {
    const label = text(x[2]);
    if (label) out.push({ url: x[1], label });
  }
  return out;
}

/** Strip a locale prefix so a locale href can be compared with an English URL. */
const unprefix = (href) => href.replace(/^\/(?:es|fr|de|pt|ru|el|ar)(?=\/|$)/, '') || '/';

function faqOf(html) {
  const m = html.match(FAQ);
  if (!m) return [];
  const out = [];
  const re = /<dt[^>]*>([\s\S]*?)<\/dt>\s*<dd[^>]*>([\s\S]*?)<\/dd>/gi;
  let x;
  while ((x = re.exec(m[1]))) {
    const q = text(x[1]);
    const a = text(x[2]);
    if (q && a) out.push([q, a]);
  }
  return out;
}

const blocksOf = (html) => [...html.matchAll(LD)].map((m) => m[2]);

/** Strip a locale prefix and normalise a URL to a site path. */
function sitePath(url) {
  if (typeof url !== 'string') return '';
  const u = (url.replace(/^https?:\/\/[^/]+/, '') || '/').split('#')[0].split('?')[0];
  return unprefix(u) || '/';
}

/** url -> unanimous label, built from the VISIBLE breadcrumb anchors of a tree.
 *
 *  This is a language's own wording for a URL: on English pages "/gallery.html"
 *  is labelled "Species" 555 times and nothing else. Only labels attested on at
 *  least three pages, with no competing label, are kept - so a one-off marketing
 *  link can never win. Used only for pages that show NO breadcrumbs at all,
 *  where the visible-trail rule has nothing to read. */
function buildCrumbMap(base, isEnglish) {
  const map = new Map();
  const skip = isEnglish ? new Set([...SKIP_DIRS, ...TARGETS]) : SKIP_DIRS;
  let entries;
  try { entries = readdirSync(join(base), { recursive: true, withFileTypes: true }); }
  catch { return map; }
  for (const e of entries) {
    if (!e.isFile() || extname(e.name) !== '.html') continue;
    const path = join(e.parentPath || e.path, e.name);
    const rel = path.slice(base.length + 1).replace(/\\/g, '/');
    if (skip.has(rel.split('/')[0])) continue;
    const html = readFileSync(path, 'utf8');
    const m = html.match(CRUMBS);
    if (!m) continue;
    const re = /<a\b[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi;
    let x;
    while ((x = re.exec(m[1]))) {
      const key = sitePath(x[1]);
      const label = text(x[2]);
      if (!key || !label) continue;
      let c = map.get(key);
      if (!c) { c = new Map(); map.set(key, c); }
      c.set(label, (c.get(label) || 0) + 1);
    }
  }
  return map;
}

/** The single unanimous label for a path, or '' when absent/ambiguous. */
function unanimous(map, path) {
  const c = map.get(path);
  if (!c || !c.size) return '';
  let best = '';
  let bestN = -1;
  let total = 0;
  for (const [label, n] of c) {
    total += n;
    if (n > bestN) { bestN = n; best = label; }
  }
  return bestN >= 3 && bestN === total ? best : '';
}

/** Ordered ListItem names from a page's BreadcrumbList, or [] if none. */
function crumbNamesOf(html) {
  for (const body of blocksOf(html)) {
    let data;
    try { data = JSON.parse(body); } catch { continue; }
    const found = [];
    const scan = (n) => {
      if (Array.isArray(n)) { n.forEach(scan); return; }
      if (!n || typeof n !== 'object') return;
      if (n['@type'] === 'BreadcrumbList' && Array.isArray(n.itemListElement)
          && !found.length) {
        for (const it of n.itemListElement) {
          if (it && typeof it.name === 'string') found.push(it.name);
        }
      }
      for (const v of Object.values(n)) if (v && typeof v === 'object') scan(v);
    };
    scan(data);
    if (found.length) return found;
  }
  return [];
}
const articleNodes = (data, acc = []) => {
  if (Array.isArray(data)) { data.forEach((v) => articleNodes(v, acc)); }
  else if (data && typeof data === 'object') {
    if (['Article', 'NewsArticle', 'BlogPosting'].includes(data['@type'])) acc.push(data);
    for (const v of Object.values(data)) if (v && typeof v === 'object') articleNodes(v, acc);
  }
  return acc;
};

const isArticle = (n) => n && typeof n === 'object'
  && ['Article', 'NewsArticle', 'BlogPosting'].includes(n['@type']);

/** Which visible element did the English generator copy headline/description from?
 *
 *  The template is per-section, so the ENGLISH page decides which candidate the
 *  generator used. But a locale mirror keeps the OLD English value in whichever
 *  field was copied, while other fields on that page were translated. So among
 *  the candidates that reproduce the English value, prefer one the locale page
 *  actually translated (its value differs from English). Choosing blindly by
 *  order picked og:title on the states/month pages, which is still English on
 *  the mirror, so the headline was silently left in English. */
function sourceOf(enHtml, lcHtml) {
  const ce = candidates(enHtml);
  const cl = candidates(lcHtml);
  const out = { headline: false, description: false };
  for (const body of blocksOf(enHtml)) {
    let data;
    try { data = JSON.parse(body); } catch { continue; }
    for (const a of articleNodes(data)) {
      if (out.headline === false && typeof a.headline === 'string') {
        const v = text(a.headline);
        const matches = CANDIDATE_ORDER.filter((k) => ce[k] && ce[k] === v);
        out.headline = matches.find((k) => cl[k] && cl[k] !== ce[k]) || matches[0] || false;
      }
      if (out.description === false && typeof a.description === 'string') {
        const v = text(a.description);
        const matches = ['desc', 'ogd'].filter((k) => ce[k] && ce[k] === v);
        out.description = matches.find((k) => cl[k] && cl[k] !== ce[k]) || matches[0] || false;
      }
    }
  }
  return out;
}

const stats = { files: 0, breadcrumb: 0, faqQuestion: 0, faqAnswer: 0,
  headline: 0, description: 0, pageName: 0, pageDesc: 0, inLanguage: 0,
  headlineFallback: 0, descFallback: 0, kept: 0 };
const keptExamples = [];

// Built once: the English site's own unanimous label for each URL, and each
// locale's. Used only as a last resort for pages with no visible breadcrumbs.
const enCrumbMap = buildCrumbMap(ROOT, true);
const locCrumbMap = new Map(TARGETS.map((c) => [c, buildCrumbMap(join(ROOT, c), false)]));

for (const code of TARGETS) {
  let entries;
  try { entries = readdirSync(join(ROOT, code), { recursive: true, withFileTypes: true }); }
  catch { continue; }

  for (const e of entries) {
    if (!e.isFile() || extname(e.name) !== '.html') continue;
    const path = join(e.parentPath || e.path, e.name);
    const rel = path.slice(ROOT.length + 1).replace(/\\/g, '/');
    if (SKIP_DIRS.has(rel.split('/')[0])) continue;
    const enPath = join(ROOT, rel.slice(code.length + 1));
    if (!existsSync(enPath)) continue;

    const html = readFileSync(path, 'utf8');
    if (!html.includes('application/ld+json')) continue;

    const enLd = readFileSync(enPath, 'utf8');
    const src = sourceOf(enLd, html);

    // The expected crumb count comes from the JSON-LD itself, which resolves
    // ambiguity when a leaf label contains " / " ("Open ocean / drift lines").
    const crumbs = crumbsOf(html, crumbNamesOf(html).length);
    // Names as they appear on the ENGLISH page. Used as the "copied verbatim"
    // evidence: a locale crumb is only rewritten when it still equals the English
    // name. A crumb the locale page already localised - even with slightly
    // different punctuation, e.g. "(Cabo/Panamá)" vs "(Cabo Panamá)" - is left
    // exactly as it is, so this pass can never degrade correct localisation.
    const enCrumbNames = crumbNamesOf(enLd);
    // A visible crumb anchor for the same URL, when there is one. Locale hrefs
    // are prefixed ("/de/states/") while JSON-LD items keep English paths.
    const crumbByUrl = new Map(crumbPairs(html).map((c) => [unprefix(c.url), c.label]));
    const faq = faqOf(html);
    const own = candidates(html);

    // Evidence for the page-level JSON-LD fields, taken from the ENGLISH page:
    // which visible English field does this page's JSON-LD name reproduce?
    // (Templates differ per page: some follow <h1>, some <title>.) The locale
    // page's own translated value of that SAME field is then the correct
    // replacement - a derivation, never a new translation.
    const enOwn = candidates(enLd);
    const enNameSrc = {};
    let enDescFor = '';
    // The English page's own Article values, used by the unmatched-field
    // fallback below: a locale Article still holding these exact strings was
    // copied verbatim by the mirror build.
    let enArticle = { headline: '', description: '' };
    const enMetaDesc = enOwn.desc;
    const same = (a, b) => a && b && a.toLowerCase() === b.toLowerCase();
    for (const body of blocksOf(enLd)) {
      let data;
      try { data = JSON.parse(body); } catch { continue; }
      const scan = (n) => {
        if (Array.isArray(n)) { n.forEach(scan); return; }
        if (!n || typeof n !== 'object') return;
        if (['WebPage', 'CollectionPage'].includes(n['@type'])
            && typeof n.name === 'string' && !enNameSrc[n['@type']]) {
          // Brand names ("Blue Seas Fishing") are legitimately shared, so they
          // never resolve to a visible field.
          const src = CANDIDATE_ORDER.find((k) => same(enOwn[k], n.name));
          if (src) enNameSrc[n['@type']] = { src, name: n.name };
        }
        if (n['@type'] === 'CollectionPage' && typeof n.description === 'string'
            && !enDescFor) {
          enDescFor = n.description;
        }
        if (isArticle(n)) {
          if (!enArticle.headline && typeof n.headline === 'string') {
            enArticle.headline = n.headline;
          }
          if (!enArticle.description && typeof n.description === 'string') {
            enArticle.description = n.description;
          }
        }
        for (const v of Object.values(n)) if (v && typeof v === 'object') scan(v);
      };
      scan(data);
    }

    let changed = 0;
    const out = html.replace(LD, (whole, open, body, close) => {
      let data;
      try { data = JSON.parse(body); } catch { return whole; }

      const visit = (node) => {
        if (Array.isArray(node)) { node.forEach(visit); return; }
        if (!node || typeof node !== 'object') return;

        const type = node['@type'];

        if (type === 'BreadcrumbList' && Array.isArray(node.itemListElement)) {
          // Two independent in-language sources, both from THIS page:
          //   1. the visible trail by position - the page's own ordered
          //      breadcrumb, which now parses correctly
          //   2. a visible crumb anchor for the same URL - only a fallback, for
          //      the handful of pages whose trail still cannot be aligned
          // Positional first matters: the page's own leaf label is authoritative.
          // The URL map can hold a SHORTER label for the same target (a body
          // link to "Bahamas" pointing at the Florida Keys / Bahamas page), and
          // using it there truncated a correct crumb to "Bahamas".
          //
          // A rewrite only happens when the current value still equals the
          // English page's name for that position, i.e. it was copied verbatim
          // by the mirror build. Anything already localised stays untouched.
          const aligned = crumbs.length === node.itemListElement.length;
          node.itemListElement.forEach((it, i) => {
            if (!it || typeof it.name !== 'string') return;
            const wasEnglish = enCrumbNames[i] === it.name;
            if (!wasEnglish) return;

            let next = aligned ? (crumbs[i] || '') : '';
            let key = '';
            if (typeof it.item === 'string') {
              key = unprefix(it.item.replace(/^https?:\/\/[^/]+/, '') || '/');
              if (!next) next = crumbByUrl.get(key) || '';
            }
            // Last resort for pages with NO visible breadcrumbs at all (the
            // visible-trail rule has nothing to read there): use this locale's
            // own unanimous label for the same URL, but only when the English
            // name also equals English's unanimous label for that URL. That
            // second clause is the proof the mapping is real - it rejects
            // "/gallery.html", where English itself says both "Species" and
            // "Species Database", so nothing inconsistent is ever propagated.
            if (!next && key) {
              const enLabel = unanimous(enCrumbMap, key);
              if (enLabel && enLabel === enCrumbNames[i]) {
                const lcLabel = unanimous(
                  locCrumbMap.get(code) || new Map(), key);
                if (lcLabel && lcLabel !== it.name) next = lcLabel;
              }
            }
            // The leaf crumb (the current page, so it has no anchor) often
            // follows the page's own <h1>. Proven per page: the ENGLISH crumb at
            // this position equals the ENGLISH <h1>; so the locale crumb should
            // equal the locale <h1>.
            if (!next && enOwn.h1 && enCrumbNames[i] === enOwn.h1
                && own.h1 && own.h1 !== it.name) {
              next = own.h1;
            }
            // Never keep the English value, and never "fix" it to itself.
            if (next && next !== it.name) {
              it.name = next; changed++; stats.breadcrumb++;
            }
          });
        }

        // WebPage.name / CollectionPage.name is the English page heading on a
        // handful of root/section pages ("Community Gallery"), while the locale
        // page's own <h1> is translated ("Galerie communautaire"). `enNameSrc`
        // records WHICH visible English field the English name reproduces
        // (<h1>, <title>, og:title…), so the mapping is proven per page rather
        // than assumed - and the locale copy of that same field is the right
        // replacement. Brand-only names resolve to no field and are skipped.
        const nameSrc = enNameSrc[type];
        if (nameSrc && typeof node.name === 'string'
            && node.name === nameSrc.name) {
          const next = own[nameSrc.src];
          if (next && next !== node.name) {
            node.name = next; changed++; stats.pageName++;
          }
        }

        // CollectionPage.description is that page's meta description on the
        // English side (measured: every residual satisfies en JSON-LD desc ==
        // en meta desc). The locale page's meta description is already
        // translated, so copying it is a derivation, not a translation.
        if (type === 'CollectionPage' && typeof node.description === 'string'
            && node.description === enDescFor && enDescFor
            && enMetaDesc && enDescFor === enMetaDesc
            && own.desc && own.desc !== node.description) {
          node.description = own.desc; changed++; stats.pageDesc++;
        }

        if (type === 'FAQPage' && Array.isArray(node.mainEntity)
            && faq.length && node.mainEntity.length === faq.length) {
          node.mainEntity.forEach((q, i) => {
            if (!q || typeof q !== 'object') return;
            if (typeof q.name === 'string' && q.name !== faq[i][0]) {
              q.name = faq[i][0]; changed++; stats.faqQuestion++;
            }
            const ans = q.acceptedAnswer;
            if (ans && typeof ans === 'object' && typeof ans.text === 'string'
                && ans.text !== faq[i][1]) {
              ans.text = faq[i][1]; changed++; stats.faqAnswer++;
            }
          });
        }

        if (isArticle(node)) {
          // Only rewrite when this page's own visible value is actually localised;
          // an English own-value would just re-introduce the defect.
          if (src.headline && typeof node.headline === 'string') {
            const next = own[src.headline];
            if (next && next !== node.headline) {
              node.headline = next; changed++; stats.headline++;
            }
          }
          if (src.description && typeof node.description === 'string') {
            const next = own[src.description];
            if (next && next !== node.description) {
              node.description = next; changed++; stats.description++;
            }
          }
          // Fallback for generators that compose a headline the English page
          // does not show anywhere - the state/month template builds "<h1> —
          // What's Biting", which matches no candidate, so sourceOf() returns
          // false and the mirror's English copy used to survive. The markup
          // then describes the ENGLISH page: proof is that the string appears
          // nowhere in this page's own visible text. Replace it with the page's
          // own visible heading / meta description - the same derivation, one
          // step wider, still never a new translation.
          if (enArticle.headline && node.headline === enArticle.headline) {
            const vis = [own.h1, own.ogStripped].find(
              (v) => v && v.length >= 15 && v.split(/\s+/).length >= 2);
            const shown = visibleBody(html).toLowerCase()
              .includes(text(node.headline).toLowerCase());
            if (vis && !shown && vis !== node.headline) {
              node.headline = vis; changed++; stats.headlineFallback++;
            }
          }
          if (enArticle.description && node.description === enArticle.description
              && own.desc && own.desc !== node.description) {
            const shown = visibleBody(html).toLowerCase()
              .includes(text(node.description).toLowerCase());
            if (!shown) {
              node.description = own.desc; changed++; stats.descFallback++;
            }
          }
        }

        if (typeof node.inLanguage === 'string' && node.inLanguage === 'en') {
          node.inLanguage = code; changed++; stats.inLanguage++;
        }

        for (const v of Object.values(node)) if (v && typeof v === 'object') visit(v);
      };
      visit(data);

      // Count what still reads English so drift is visible without a separate
      // audit. Only meaningful on ru/el/ar: a Spanish headline is Latin script
      // by nature, so script alone cannot flag it there.
      if (NON_LATIN.has(code)) for (const a of articleNodes(data)) {
        for (const k of ['headline', 'description']) {
          const v = a[k];
          if (typeof v === 'string' && v.length > 20 && /[A-Za-z]{4,}/.test(v)
              && !/[\u0400-\u04ff\u0600-\u06ff\u0370-\u03ff]/.test(v)) {
            stats.kept++;
            if (keptExamples.length < 8) keptExamples.push([rel, k, v.slice(0, 70)]);
          }
        }
      }

      return changed ? open + JSON.stringify(data) + close : whole;
    });

    if (!changed) continue;
    stats.files++;
    if (!DRY) writeFileSync(path, out);
  }
}

const parts = Object.entries(stats).map(([k, v]) => `${k}=${v}`).join(' ');
console.log(`locale JSON-LD: ${parts}${DRY ? '  (dry run)' : ''}`);
if (keptExamples.length) {
  console.log('\nheadline/description still Latin-script (audit sample):');
  for (const [rel, key, v] of keptExamples) console.log(`  ${rel} [${key}] ${v}`);
}
