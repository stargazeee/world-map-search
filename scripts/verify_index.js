// Verifies that the generated MiniSearch index can be loaded and queried.
const fs = require('fs');
const path = require('path');
const MiniSearch = require('../vendor/minisearch.js');

const root = path.resolve(__dirname, '..');
const raw = fs.readFileSync(path.join(root, 'data/processed/search-index.json'), 'utf8');
const indexData = JSON.parse(raw);
const places = JSON.parse(fs.readFileSync(path.join(root, 'data/processed/places.json'), 'utf8'));
const byId = new Map(places.map((p) => [p.id, p]));

const options = {
  fields: ['name', 'ascii_name', 'alt_names', 'hierarchy'],
  idField: 'id',
  tokenize: (value) => value.toLowerCase().split(/[^\w]+/).filter((x) => x.length >= 2),
  processTerm: (term) => term.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase(),
  searchOptions: { boostDocument: () => 1 },
};

const index = MiniSearch.loadJSON(JSON.stringify(indexData), options);
console.log(`loaded ${index.documentCount} documents, ${index.termCount} terms`);

const expected = {
  India: 'country',
  Tirupati: 'city',
  Chittoor: 'city',
  Paris: 'city',
  Georgia: 'country',
  'New York': 'city',
};

let failed = false;
for (const [query, wantedType] of Object.entries(expected)) {
  const results = index.search(query, { prefix: true, fuzzy: 0.2, combineWith: 'and' });
  const best = results.map((r) => byId.get(r.id)).find((p) => p && p.type === wantedType);
  if (!best) {
    console.error(`FAIL ${query}: no ${wantedType} result (top: ${results.slice(0, 3).map((r) => r.id).join(', ')})`);
    failed = true;
  } else {
    console.log(`ok   ${query}: ${best.name} / ${best.type} (${best.lat}, ${best.lon})`);
  }
}
process.exit(failed ? 1 : 0);
