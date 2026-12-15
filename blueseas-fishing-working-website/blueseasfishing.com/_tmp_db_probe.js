const fs = require('fs');
const vm = require('vm');
const ctx = { window: {} };
vm.createContext(ctx);
for (const f of ['species-db.js','species-db.enriched.js','species-db.expanded.js','species-db.regions.js']) {
  const src = fs.readFileSync('de/' + f, 'utf8');
  try { vm.runInContext(src, ctx, { filename: f }); } catch (e) { console.log('ERR', f, e.message); }
}
const db = ctx.window.SPECIES_DB || [];
console.log('rows', db.length);
const want = ['california-sheephead','pacific-sanddab','lingcod','pollock','sablefish','steelhead','pacific-cod','haddock','atlantic-halibut','pacific-halibut'];
for (const s of want) {
  const r = db.find((x) => x.slug === s);
  console.log((s + '').padEnd(22), r ? JSON.stringify({ name: r.name, sci: r.sci }) : 'MISSING');
}
