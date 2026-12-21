# World Map Search

A static, offline-capable full-world map with local country, city, state and district search. Search runs entirely in the browser using MiniSearch over a prebuilt index — no backend, no geocoding API calls at search time.

## Features

- Full-screen Leaflet map with OpenStreetMap tiles and attribution.
- Debounced autocomplete (8 suggestions) with type icons and `City, State, Country` context.
- Ranking: exact/prefix matches first, then country → city → admin1 → admin2, then population.
- Duplicate names are listed separately with their country (e.g. Georgia,Springfield).
- Selecting a result drops a pin, flies to it, opens a rich popup (flag, hierarchy, coordinates, population) and lazy-loads/highlights a boundary where available.
- Country names are available via the layer control but hidden by default, keeping the default view uncluttered. Gold-highlighted capitals (235 resolved from local GeoNames city data) are visible by default and toggleable.
- Country and admin1 boundaries for all countries (Natural Earth); India ADM1/ADM2 boundaries from geoBoundaries.
- Single-world-copy map (no horizontal mirroring): `noWrap` tiles, bounds clamping, and a viewport-derived minimum zoom that shows the entire world when zoomed out.
- Clear/reset, locate-me, URL hash restoration (`#q=Tirupati`), dark/light theme, keyboard navigation and responsive layout.
- Click the map to see the nearest indexed place.

## Quick start

```bash
# 1. Install Python build dependencies
python -m pip install -r requirements.txt

# 2. Build all data (downloads raw datasets if missing)
python scripts/build_data.py

# 3. Serve locally
python -m http.server 8000
```

Open <http://localhost:8000/>. The app and search stack (Leaflet, MiniSearch) are bundled in `vendor/`, so search and data work offline; OSM base tiles still need an internet connection.

## Data pipeline

`python scripts/build_data.py` is the one-command end-to-end pipeline:

1. `scripts/download_data.py` downloads/extracts all datasets into `data/raw/` (or skips valid existing files), including geoBoundaries for the ISO3 codes listed in that script.
2. Natural Earth geometries are simplified with Shapely and written to `data/processed/boundaries/<ISO2>.geojson` (one lazily loaded file per country).
3. `data/processed/countries.json`, `places.json` and `search-index.json` are written.

Output sizes from the completed build:

- `countries.json`: 239 countries (~85 KiB metadata + capital coordinates, ~101 KiB total)
- `places.json`: 39,864 places, ~11 MiB raw
- `search-index.json`: ~5.35 MiB raw, ~1.18 MiB gzipped (well under the 10 MB target)
- `boundaries/`: 241 files, ~8 MiB total

## Tests

```bash
python scripts/test_queries.py      # data + real MiniSearch index (India, Tirupati, Chittoor, Paris, Georgia, New York)
python scripts/browser_test.py      # optional: real Chromium test (pip install playwright && playwright install chromium)
```

`scripts/verify_index.js` is invoked by the Python test and loads the generated index through the browser's MiniSearch build.

## Extending to more countries

1. Edit `COUNTRIES` in `scripts/download_data.py` to add ISO3 codes, e.g. `("IND", "USA", "GBR")`.
2. Re-run `python scripts/build_data.py`. The ADM1/ADM2 GeoJSON files are simplified and merged into the country's lazy boundary file automatically.
3. To add a different boundary provider, place a GeoJSON named `geoboundaries-<ISO3>-ADM1.geojson` / `-ADM2.geojson` in `data/raw/` using the same `shapeName` property convention.

## Offline notes

- All application files, data and libraries are local. Serve over HTTP (`python -m http.server`) rather than `file://` so `fetch()` works.
- Base-map tiles require network access. For fully air-gapped use, pre-seed a tile cache or swap the `L.tileLayer` URL in `app.js` for a local tile directory.

## Licences

See [DATA_SOURCES.md](DATA_SOURCES.md).
