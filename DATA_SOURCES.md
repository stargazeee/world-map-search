# Data sources and licences

All raw downloads are stored in `data/raw/` (git-ignored). The build script records the exact source URLs in `scripts/download_data.py`.

| Dataset | Source | Use | Licence / attribution |
|---|---|---|---|
| Natural Earth `admin_0_countries` 50m + 110m | [naturalearthdata.com](https://www.naturalearthdata.com/about/terms-of-use/) via [natural-earth-vector GitHub mirror](https://github.com/nvkelso/natural-earth-vector) | Country centroids, metadata, country boundary polygons | Public domain |
| Natural Earth `admin_1_states_provinces` 10m | Same mirror | State/province names, points and boundaries | Public domain |
| GeoNames `cities15000.zip` | [download.geonames.org](https://download.geonames.org/export/dump/) | Cities with population ≥ 15,000 | [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) |
| GeoNames `admin1CodesASCII.txt`, `admin2Codes.txt`, `countryInfo.txt` | Same GeoNames dump | Admin hierarchy names, ISO codes, capital, population, area, currency | CC BY 4.0 |
| GeoNames `alternateNamesV2.zip` (English, Hindi, Telugu filtered) | Same GeoNames dump | Multilingual search aliases | CC BY 4.0 |
| geoBoundaries India ADM1 | [geoboundaries.org](https://www.geoboundaries.org/) API | Indian state polygons | CC BY 2.5 India (DataMeet India community) |
| geoBoundaries India ADM2 | [geoboundaries.org](https://www.geoboundaries.org/) API | Indian district polygons | ODbL 1.0 (Pathways Data Pvt. Ltd., lgdirectory.gov.in) |
| Leaflet 1.9.4 | [unpkg](https://unpkg.com/leaflet@1.9.4/) | Map rendering (bundled locally) | BSD 2-Clause |
| MiniSearch 7.1.1 | [jsDelivr](https://cdn.jsdelivr.net/npm/minisearch@7.1.1/) | Client-side search (bundled locally) | MIT |
| OSMap tiles | [OpenStreetMap](https://tile.openstreetmap.org/) | Base map tiles (requires network) | © OpenStreetMap contributors, ODbL |

The processed files are derived works of the above sources and carry the same attribution requirements. See the footer attribution rendered by Leaflet on the map.
