#!/usr/bin/env python3
"""Smoke tests for the prepared data and search index.

Run: python scripts/test_queries.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "India": "country",
    "Tirupati": "city",
    "Chittoor": "city",
    "Paris": "city",
    "Georgia": "country",
    "New York": "city",
}


def main() -> int:
    places_path = ROOT / "data" / "processed" / "places.json"
    index_path = ROOT / "data" / "processed" / "search-index.json"
    for path in (places_path, index_path):
        if not path.exists():
            print(f"FAIL missing {path.relative_to(ROOT)} — run python scripts/build_data.py")
            return 1

    countries_path = ROOT / "data" / "processed" / "countries.json"
    if not countries_path.exists():
        print(f"FAIL missing {countries_path.relative_to(ROOT)} — run python scripts/build_data.py")
        return 1
    countries = json.loads(countries_path.read_text(encoding="utf-8"))
    with_capitals = [c for c in countries if c.get("capital_lat") is not None and c.get("capital_lon") is not None]
    if len(with_capitals) < 200:
        print(f"FAIL only {len(with_capitals)} countries have capital coordinates")
        return 1
    print(f"ok   capitals highlighted: {len(with_capitals)}/{len(countries)} countries")

    places = json.loads(places_path.read_text(encoding="utf-8"))
    by_name: dict[str, list[dict]] = {}
    for place in places:
        names = {place["name"].lower(), place.get("ascii", "").lower()}
        names.update(str(alt).lower() for alt in place.get("alt_names", []))
        for name in names:
            if name:
                by_name.setdefault(name, []).append(place)

    failed = False
    for query, wanted_type in EXPECTED.items():
        matches = by_name.get(query.lower(), [])
        match = next((p for p in matches if p["type"] == wanted_type), None)
        if not match:
            print(f"FAIL {query}: expected a {wanted_type} place, got {[p['name'] for p in matches][:5]}")
            failed = True
            continue
        if not (-90 <= match["lat"] <= 90 and -180 <= match["lon"] <= 180):
            print(f"FAIL {query}: invalid coordinates {match['lat']}, {match['lon']}")
            failed = True
            continue
        print(f"ok   {query}: {match['name']} / {match['type']} ({match['lat']:.4f}, {match['lon']:.4f})")

    # Verify the actual MiniSearch binary index through Node as the browser does.
    verifier = ROOT / "scripts" / "verify_index.js"
    result = subprocess.run(["node", str(verifier)], cwd=ROOT, text=True, capture_output=True)
    print(result.stdout.strip())
    if result.returncode != 0:
        print(result.stderr.strip())
        print("FAIL MiniSearch index verification")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
