#!/usr/bin/env python3
"""Download and extract all raw datasets used by the build pipeline.

All files are stored in data/raw. Downloads are streamed and validated by file
size where known. The script is safe to re-run: already valid files are kept.
"""
from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
USER_AGENT = "world-map-search-data-builder/1.0 (offline static map demo)"

SOURCES = {
    "countries_110m": (
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_admin_0_countries.geojson",
        "ne_110m_admin_0_countries.geojson",
        100_000,
    ),
    "countries_50m": (
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson",
        "ne_50m_admin_0_countries.geojson",
        500_000,
    ),
    "admin1_world": (
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson",
        "ne_10m_admin_1_states_provinces.geojson",
        5_000_000,
    ),
    "cities": (
        "https://download.geonames.org/export/dump/cities15000.zip",
        "cities15000.zip",
        1_000_000,
    ),
    "admin1_codes": (
        "https://download.geonames.org/export/dump/admin1CodesASCII.txt",
        "admin1CodesASCII.txt",
        10_000,
    ),
    "admin2_codes": (
        "https://download.geonames.org/export/dump/admin2Codes.txt",
        "admin2Codes.txt",
        100_000,
    ),
    "country_info": (
        "https://download.geonames.org/export/dump/countryInfo.txt",
        "countryInfo.txt",
        30_000,
    ),
    "alternate_names": (
        "https://download.geonames.org/export/dump/alternateNamesV2.zip",
        "alternateNamesV2.zip",
        100_000_000,
    ),
}


def fetch(url: str, destination: Path, minimum: int, attempts: int = 3) -> None:
    if destination.exists() and destination.stat().st_size >= minimum:
        print(f"skip  {destination.name} ({destination.stat().st_size:,} bytes)")
        return
    for attempt in range(1, attempts + 1):
        try:
            with requests.get(
                url, stream=True, timeout=(20, 120), headers={"User-Agent": USER_AGENT}
            ) as response:
                response.raise_for_status()
                tmp = destination.with_suffix(destination.suffix + ".part")
                total = 0
                with tmp.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            handle.write(chunk)
                            total += len(chunk)
                if total < minimum:
                    raise IOError(f"download too small: {total} < {minimum}")
                tmp.replace(destination)
                print(f"fetch {destination.name} ({total:,} bytes)")
                return
        except Exception as exc:  # network retry loop
            print(f"retry {destination.name} ({attempt}/{attempts}): {exc}")
            time.sleep(2 * attempt)
    raise RuntimeError(f"failed to download {url}")


def extract_zip(archive: Path, members: dict[str, str], alternate: bool = False) -> None:
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        for member, target_name in members.items():
            target = RAW / target_name
            if target.exists() and target.stat().st_size > 0:
                print(f"skip  {target_name} (already extracted)")
                continue
            if member not in names:
                raise FileNotFoundError(f"{member} not found in {archive.name}")
            if alternate:
                # Keep only the languages we use for search: English, Hindi,
                # Telugu, plus the official/ASCII forms. This shrinks a 200 MB
                # download to a few MB without losing useful search terms.
                selected = []
                with zf.open(member) as source:
                    for raw in source:
                        line = raw.decode("utf-8", "replace")
                        parts = line.rstrip("\n").split("\t")
                        if len(parts) >= 4 and parts[2] in {"en", "hi", "te"}:
                            selected.append(line)
                target.write_text("".join(selected), encoding="utf-8")
            else:
                target.write_bytes(zf.read(member))
            print(f"extract {target_name} ({target.stat().st_size:,} bytes)")


def fetch_geoboundaries(iso3: str, level: str) -> None:
    api = f"https://www.geoboundaries.org/api/current/gbOpen/{iso3}/{level}/"
    response = requests.get(api, timeout=60, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    meta = response.json()
    url = meta.get("simplifiedGeometryGeoJSON") or meta.get("gjDownloadURL")
    if not url:
        raise RuntimeError(f"no GeoJSON URL returned for {iso3} {level}")
    destination = RAW / f"geoboundaries-{iso3}-{level}.geojson"
    if not destination.exists() or destination.stat().st_size < 1000:
        fetch(url, destination, 1000)
    (RAW / f"geoboundaries-{iso3}-{level}-meta.json").write_text(
        __import__("json").dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"meta   {destination.name} <- {meta.get('boundaryLicense')}")


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    print(f"raw directory: {RAW}")
    for key, (url, name, minimum) in SOURCES.items():
        print(f"\n[{key}] {url}")
        fetch(url, RAW / name, minimum)
    extract_zip(
        RAW / "cities15000.zip",
        {"cities15000.txt": "cities15000.txt"},
    )
    extract_zip(
        RAW / "alternateNamesV2.zip",
        {"alternateNamesV2.txt": "alternateNamesFiltered.txt"},
        alternate=True,
    )
    # India is the minimum required ADM1/ADM2 coverage. Add ISO3 codes here to
    # extend boundary availability to more countries.
    for iso3 in ("IND",):
        for level in ("ADM1", "ADM2"):
            try:
                fetch_geoboundaries(iso3, level)
            except Exception as exc:
                print(f"WARNING: geoBoundaries {iso3} {level} failed: {exc}")
    print("\nDownload step complete.")


if __name__ == "__main__":
    main()
