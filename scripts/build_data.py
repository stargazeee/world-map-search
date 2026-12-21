#!/usr/bin/env python3
"""End-to-end build of the compact static data files.

Run: python scripts/build_data.py

Reads everything in data/raw and writes:
  data/processed/countries.json
  data/processed/places.json
  data/processed/boundaries/*.geojson
  data/processed/search-index.json
"""
from __future__ import annotations

import gzip
import json
import math
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
BOUNDARIES = OUT / "boundaries"

TOKEN_RE = re.compile(r"[^\w]+", re.UNICODE)
SKIP_ALT = {
    "geonames", "wikipedia", "www", "http", "https", "link", "email", "fax",
    "phone", "postal code", "postcode", "zip", "utc", "time zone", "timezone",
}
CAPITAL_ALIASES = {
    "ulaanbaatar": "Ulan Bator",
    "nur sultan": "Astana",
    "el aaiun": "Laayoune",
    "melekeok": "Ngerulmud",
}


def ascii_fold(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.split(ascii_fold(text).lower()) if len(t) >= 2]


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, obj: Any, compact: bool = True) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else (",", ": "))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def bbox_of(geom: BaseGeometry) -> list[float] | None:
    if geom.is_empty:
        return None
    minx, miny, maxx, maxy = geom.bounds
    if not all(math.isfinite(v) for v in (minx, miny, maxx, maxy)):
        return None
    return [round(v, 5) for v in (miny, minx, maxy, maxx)]  # south west north east


def centroid_of(geom: BaseGeometry, fallback: tuple[float, float] | None = None) -> tuple[float, float]:
    try:
        point = geom.representative_point()
        if not point.is_empty and math.isfinite(point.x) and math.isfinite(point.y):
            return round(float(point.y), 5), round(float(point.x), 5)
    except Exception:
        pass
    if fallback:
        return fallback
    minx, miny, maxx, maxy = geom.bounds
    return round((miny + maxy) / 2, 5), round((minx + maxx) / 2, 5)


def country_flag(iso2: str) -> str:
    if len(iso2) != 2 or not iso2.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(ch.upper()) - ord("A")) for ch in iso2)


def normalise_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", ascii_fold(text).lower()).strip()


def load_city_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    path = RAW / "cities15000.txt"
    if not path.exists():
        return rows
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            fields = line.rstrip("\n").split("\t")
            if len(fields) >= 19:
                rows.append(fields)
    return rows


def find_capital(
    country_code: str,
    capital_name: str,
    cities_by_country: dict[str, list[list[str]]],
    alt_names: dict[str, list[str]],
) -> dict[str, Any] | None:
    candidates = cities_by_country.get(country_code, [])
    if not candidates or not capital_name:
        return None
    key = normalise_name(capital_name)
    key = CAPITAL_ALIASES.get(key, capital_name)
    key = normalise_name(key)

    def to_city(fields: list[str]) -> dict[str, Any]:
        return {
            "id": fields[0],
            "name": fields[1],
            "lat": float(fields[4]),
            "lon": float(fields[5]),
            "population": int(fields[14]) if fields[14].isdigit() else 0,
        }

    for fields in candidates:
        if key in {normalise_name(alt) for alt in alt_names.get(fields[0], [])}:
            return to_city(fields)
    exact = [f for f in candidates if normalise_name(f[1]) == key]
    if exact:
        return to_city(max(exact, key=lambda f: int(f[14]) if f[14].isdigit() else 0))
    partial = [
        f for f in candidates
        if normalise_name(f[1]) and (
            key in normalise_name(f[1]) or normalise_name(f[1]) in key
        )
    ]
    if partial:
        return to_city(max(partial, key=lambda f: int(f[14]) if f[14].isdigit() else 0))
    # Final fallback for spelling variants (e.g. Ulaanbaatar / Ulan Bator).
    best_fields = None
    best_score = 0.0
    for fields in candidates:
        choices = [normalise_name(fields[1])]
        choices.extend(normalise_name(alt) for alt in alt_names.get(fields[0], []))
        score = max((SequenceMatcher(None, key, choice).ratio()
                     for choice in choices if choice), default=0.0)
        if score > best_score:
            best_score, best_fields = score, fields
    if best_fields and best_score >= 0.74:
        return to_city(best_fields)
    return None


def load_country_info() -> dict[str, dict[str, Any]]:
    info: dict[str, dict[str, Any]] = {}
    path = RAW / "countryInfo.txt"
    if not path.exists():
        return info
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 14:
                continue
            iso2, iso3 = f[0], f[1]
            try:
                population = int(f[7])
            except ValueError:
                population = None
            try:
                area = float(f[6])
            except ValueError:
                area = None
            info[iso3] = {
                "iso2": iso2,
                "iso3": iso3,
                "name": f[4],
                "capital": f[5],
                "area": area,
                "population": population,
                "continent": {"AF": "Africa", "AS": "Asia", "EU": "Europe", "NA": "North America",
                              "SA": "South America", "OC": "Oceania", "AN": "Antarctica"}.get(f[8], f[8]),
                "currency": f[11],
            }
    return info


def load_alt_names() -> dict[str, list[str]]:
    alts: dict[str, set[str]] = {}
    path = RAW / "alternateNamesFiltered.txt"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            f = line.rstrip("\n").split("\t")
            if len(f) < 4:
                continue
            nid, name, lang = f[0], f[1], f[2]
            name = name.strip()
            if not name or len(name) < 3 or len(name) > 80:
                continue
            if any(skip in name.lower() for skip in SKIP_ALT):
                continue
            alts.setdefault(nid, set()).add(name)
    return {k: sorted(v)[:12] for k, v in alts.items()}


def load_admin_codes() -> tuple[dict[str, str], dict[str, str]]:
    a1: dict[str, str] = {}
    a2: dict[str, str] = {}
    for path, target in ((RAW / "admin1CodesASCII.txt", a1), (RAW / "admin2Codes.txt", a2)):
        if not path.exists():
            continue
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                f = line.rstrip("\n").split("\t")
                target[f[0]] = f[1]
    return a1, a2


def simplify_geom(geom: BaseGeometry, tolerance: float) -> BaseGeometry:
    if tolerance <= 0 or geom.geom_type in {"Point", "MultiPoint"}:
        return geom
    simplified = geom.simplify(tolerance, preserve_topology=True)
    return simplified if not simplified.is_empty else geom


def load_geoboundary(iso3: str, level: str) -> dict[str, Any] | None:
    path = RAW / f"geoboundaries-{iso3}-{level}.geojson"
    if not path.exists():
        return None
    data = read_json(path)
    features = []
    for feature in data.get("features", []):
        props = feature.get("properties", {})
        geom = shape(feature["geometry"])
        name = props.get("shapeName") or props.get("name") or ""
        features.append({
            "type": "Feature",
            "properties": {
                "name": name,
                "iso": props.get("shapeISO") or "",
                "level": level.lower(),
                "shapeID": props.get("shapeID", ""),
            },
            "geometry": mapping(simplify_geom(geom, 0.0008)),
        })
    return {"type": "FeatureCollection", "features": features}


def append_boundary(path: Path, features: list[dict[str, Any]]) -> None:
    if path.exists():
        existing = read_json(path)
        existing["features"] = features + existing["features"]
        write_json(path, existing)
    else:
        write_json(path, {"type": "FeatureCollection", "features": features})


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    BOUNDARIES.mkdir(parents=True, exist_ok=True)

    # One-command pipeline: fetch/extract raw data first if it is not present.
    required = [
        RAW / "ne_50m_admin_0_countries.geojson",
        RAW / "ne_10m_admin_1_states_provinces.geojson",
        RAW / "cities15000.txt",
        RAW / "admin1CodesASCII.txt",
        RAW / "admin2Codes.txt",
        RAW / "countryInfo.txt",
    ]
    if not all(path.exists() for path in required):
        print("Raw data missing — downloading datasets…")
        from download_data import main as download_main
        download_main()
    else:
        print("Raw data present — skipping download")

    # Start each build from an empty boundary directory to avoid stale files.
    for old in BOUNDARIES.glob("*.geojson"):
        old.unlink()

    country_info = load_country_info()
    alt_names = load_alt_names()
    admin1_codes, admin2_codes = load_admin_codes()
    countries_raw = read_json(RAW / "ne_50m_admin_0_countries.geojson")
    admin1_raw = read_json(RAW / "ne_10m_admin_1_states_provinces.geojson")
    city_rows = load_city_rows()
    cities_by_country: dict[str, list[list[str]]] = {}
    for row in city_rows:
        cities_by_country.setdefault(row[8], []).append(row)

    countries: list[dict[str, Any]] = []
    capital_matches = 0
    unmatched_capitals: list[str] = []
    places: list[dict[str, Any]] = []
    country_boundaries: dict[str, dict[str, Any]] = {}
    admin1_boundaries: dict[str, dict[str, Any]] = {}
    iso3_to_iso2: dict[str, str] = {}

    # ---- countries -------------------------------------------------------
    for feature in countries_raw["features"]:
        props = feature["properties"]
        geom = shape(feature["geometry"])
        iso2 = props.get("ISO_A2_EH") or props.get("ISO_A2") or props.get("WB_A2") or ""
        iso3 = props.get("ISO_A3_EH") or props.get("ISO_A3") or props.get("ADM0_A3") or ""
        if iso2 == "-99":
            iso2 = country_info.get(iso3, {}).get("iso2", "")
        if iso3 == "-99":
            iso3 = country_info.get(iso2, {}).get("iso3", "")
        meta = country_info.get(iso3, {})
        name = props.get("NAME_EN") or props.get("NAME") or meta.get("name") or iso3
        if not name or not iso2:
            continue
        iso3_to_iso2[iso3] = iso2
        lat, lon = centroid_of(geom, (props.get("LABEL_Y"), props.get("LABEL_X")))
        alt = sorted({value for key, value in props.items()
                      if key.startswith("NAME_") and isinstance(value, str) and value and value != name})
        capital = meta.get("capital") or ""
        capital_city = find_capital(iso2, capital, cities_by_country, alt_names)
        if capital_city:
            capital_matches += 1
        elif capital:
            unmatched_capitals.append(f"{name}: {capital}")
        country = {
            "name": name,
            "iso2": iso2,
            "iso3": iso3,
            "capital": capital,
            "capital_lat": capital_city["lat"] if capital_city else None,
            "capital_lon": capital_city["lon"] if capital_city else None,
            "capital_id": f"P:{capital_city['id']}" if capital_city else None,
            "continent": meta.get("continent") or props.get("CONTINENT") or "",
            "population": meta.get("population") or props.get("POP_EST") or 0,
            "area": meta.get("area") or 0,
            "lat": lat,
            "lon": lon,
            "bbox": bbox_of(geom),
            "currency": meta.get("currency", ""),
            "alt_names": alt[:8],
        }
        countries.append(country)
        places.append({
            "id": f"C:{iso2}",
            "name": name,
            "ascii": ascii_fold(name),
            "alt_names": country["alt_names"],
            "type": "country",
            "country": name,
            "country_code": iso2,
            "iso3": iso3,
            "admin1": "",
            "admin2": "",
            "lat": lat,
            "lon": lon,
            "population": country["population"],
            "bbox": country["bbox"],
            "boundary": iso2,
            "flag": country_flag(iso2),
        })
        country_boundaries[iso2] = {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "properties": {"name": name, "iso2": iso2, "iso3": iso3, "level": "country"},
                "geometry": mapping(simplify_geom(geom, 0.02)),
            }],
        }

    # ---- admin1 (states / provinces) ------------------------------------
    for feature in admin1_raw["features"]:
        props = feature["properties"]
        iso2 = props.get("iso_a2") or ""
        name = props.get("name_en") or props.get("name") or ""
        if not name or not iso2:
            continue
        geom = shape(feature["geometry"])
        lat, lon = props.get("latitude"), props.get("longitude")
        if lat is None or lon is None:
            lat, lon = centroid_of(geom)
        code = props.get("gn_a1_code") or props.get("iso_3166_2") or ""
        alt = [value for value in (props.get("name_alt"), props.get("name"), props.get("gn_name"))
               if value and value != name]
        admin1_boundaries.setdefault(iso2, {"type": "FeatureCollection", "features": []})["features"].append({
            "type": "Feature",
            "properties": {
                "name": name,
                "iso": props.get("iso_3166_2") or "",
                "level": "admin1",
            },
            "geometry": mapping(simplify_geom(geom, 0.015)),
        })
        places.append({
            "id": f"A1:{iso2}:{code or name}",
            "name": name,
            "ascii": ascii_fold(name),
            "alt_names": list(dict.fromkeys(alt))[:5],
            "type": "admin1",
            "country": props.get("admin") or iso2,
            "country_code": iso2,
            "iso3": next((k for k, v in iso3_to_iso2.items() if v == iso2), ""),
            "admin1": name,
            "admin2": "",
            "lat": round(float(lat), 5),
            "lon": round(float(lon), 5),
            "population": props.get("POP_EST") or 0,
            "bbox": bbox_of(geom),
            "boundary": iso2,
            "flag": country_flag(iso2),
        })

    # ---- cities -----------------------------------------------------------
    cities_path = RAW / "cities15000.txt"
    if cities_path.exists():
        with cities_path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                f = line.rstrip("\n").split("\t")
                if len(f) < 19:
                    continue
                nid, name, ascii_name = f[0], f[1], f[2]
                alt = list(dict.fromkeys(
                    alt_names.get(nid, []) + [name, name.replace(" City", "")]
                ))[:8]
                lat, lon = float(f[4]), float(f[5])
                country_code = f[8]
                admin1_code = f[10]
                admin2_code = f[12]
                population = int(f[14]) if f[14].isdigit() else 0
                a1name = admin1_codes.get(f"{country_code}.{admin1_code}", "")
                a2name = admin2_codes.get(f"{country_code}.{admin1_code}.{admin2_code}", "")
                country_name = country_code
                for country in countries:
                    if country["iso2"] == country_code:
                        country_name = country["name"]
                        break
                places.append({
                    "id": f"P:{nid}",
                    "name": name,
                    "ascii": ascii_name or ascii_fold(name),
                    "alt_names": alt,
                    "type": "city",
                    "country": country_name,
                    "country_code": country_code,
                    "iso3": next((k for k, v in iso3_to_iso2.items() if v == country_code), ""),
                    "admin1": a1name,
                    "admin2": a2name,
                    "lat": lat,
                    "lon": lon,
                    "population": population,
                    "bbox": None,
                    "boundary": None,
                    "flag": country_flag(country_code),
                })

    # ---- geoBoundaries admin1 and admin2 (India by default) --------------
    for path in sorted(RAW.glob("geoboundaries-*-ADM2.geojson")):
        iso3 = path.name.split("-")[1]
        iso2 = country_info.get(iso3, {}).get("iso2", iso3[:2])
        meta_path = RAW / f"geoboundaries-{iso3}-ADM2-meta.json"
        license_text = read_json(meta_path).get("boundaryLicense", "") if meta_path.exists() else ""
        data = read_json(path)
        features = []
        for feature in data.get("features", []):
            props = feature.get("properties", {})
            name = props.get("shapeName") or ""
            if not name:
                continue
            geom = shape(feature["geometry"])
            lat, lon = centroid_of(geom)
            features.append({
                "type": "Feature",
                "properties": {
                    "name": name,
                    "iso": props.get("shapeISO") or "",
                    "level": "admin2",
                    "shapeID": props.get("shapeID", ""),
                },
                "geometry": mapping(simplify_geom(geom, 0.0005)),
            })
            places.append({
                "id": f"A2:{iso3}:{props.get('shapeID', name)}",
                "name": name,
                "ascii": ascii_fold(name),
                "alt_names": [],
                "type": "admin2",
                "country": country_info.get(iso3, {}).get("name", iso3),
                "country_code": iso2,
                "iso3": iso3,
                "admin1": "",
                "admin2": name,
                "lat": lat,
                "lon": lon,
                "population": 0,
                "bbox": bbox_of(geom),
                "boundary": iso2,
                "flag": country_flag(iso2),
            })
        append_boundary(BOUNDARIES / f"{iso2}.geojson", features)
        print(f"boundaries {iso2}.geojson: +{len(features)} admin2 features, licence={license_text}")
        adm1 = load_geoboundary(iso3, "ADM1")
        if adm1:
            append_boundary(BOUNDARIES / f"{iso2}.geojson", adm1["features"])
            print(f"boundaries {iso2}.geojson: +{len(adm1['features'])} admin1 features")

    # ---- write compact data ----------------------------------------------
    size_countries = write_json(OUT / "countries.json", countries)
    size_places = write_json(OUT / "places.json", places)
    for iso2, fc in country_boundaries.items():
        write_json(BOUNDARIES / f"{iso2}.geojson", fc)
    for iso2, fc in admin1_boundaries.items():
        path = BOUNDARIES / f"{iso2}.geojson"
        if path.exists():
            existing = read_json(path)
            existing["features"].extend(fc["features"])
            write_json(path, existing)
        else:
            write_json(path, fc)

    # ---- MiniSearch-compatible index (tokenisation mirrored from app.js) --
    fields = ["name", "ascii_name", "alt_names", "hierarchy"]
    field_ids = {name: idx for idx, name in enumerate(fields)}
    document_ids: dict[str, str] = {}
    field_length: dict[str, list[int]] = {}
    average_field_length = [0.0] * len(fields)
    index: dict[str, dict[str, dict[str, int]]] = {}
    seen_ids: set[str] = set()
    for short_id, place in enumerate(places):
        doc_id = place["id"]
        if doc_id in seen_ids:
            doc_id = f"{doc_id}~{short_id}"
            place["id"] = doc_id
        seen_ids.add(doc_id)
        document_ids[str(short_id)] = doc_id
        hierarchy = " ".join(str(place.get(key, "")) for key in ("country", "admin1", "admin2"))
        field_values = [place["name"], place.get("ascii", place["name"]), place["alt_names"], hierarchy]
        lengths = []
        for field_idx, value in enumerate(field_values):
            unique = set(tokens(" ".join(value) if isinstance(value, list) else str(value)))
            lengths.append(len(unique))
            old_avg = average_field_length[field_idx]
            average_field_length[field_idx] = (old_avg * short_id + len(unique)) / (short_id + 1)
            for term in unique:
                index.setdefault(term, {}).setdefault(str(field_idx), {})[str(short_id)] = 1
        field_length[str(short_id)] = lengths

    search_index = {
        "documentCount": len(places),
        "nextId": len(places),
        "documentIds": document_ids,
        "fieldIds": field_ids,
        "fieldLength": field_length,
        "storedFields": {},
        "averageFieldLength": average_field_length,
        "dirtCount": 0,
        "index": [[term, fields_map] for term, fields_map in sorted(index.items())],
        "serializationVersion": 2,
    }
    payload = json.dumps(search_index, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    size_index = (OUT / "search-index.json").write_bytes(payload)
    gzipped = gzip.compress(payload, 9)

    print("\nBuild complete")
    print(f"capitals matched to cities: {capital_matches}/{sum(1 for c in countries if c['capital'])}")
    if unmatched_capitals:
        print(f"capitals without city coordinates: {len(unmatched_capitals)} (e.g. {', '.join(unmatched_capitals[:5])})")
    print(f"countries.json: {size_countries / 1024:.1f} KiB, {len(countries)} countries")
    print(f"places.json:    {size_places / 1024:.1f} KiB, {len(places)} places")
    print(f"search-index:   {size_index / 1024 / 1024:.2f} MiB raw, {len(gzipped) / 1024 / 1024:.2f} MiB gzipped, {len(index):,} terms")
    boundary_files = sorted(BOUNDARIES.glob("*.geojson"))
    print(f"boundaries:     {len(boundary_files)} files, {sum(f.stat().st_size for f in boundary_files) / 1024 / 1024:.2f} MiB total")


if __name__ == "__main__":
    main()
