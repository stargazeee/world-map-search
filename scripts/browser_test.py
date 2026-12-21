#!/usr/bin/env python3
"""Optional real-browser smoke test (requires playwright + a Chromium install)."""
from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_function("() => document.querySelector('#status').textContent.includes('Ready')", timeout=30000)

        # Map is locked to a single world copy and zoomed out far enough that
        # the whole world fits in the viewport.
        map_options = page.evaluate("""() => {
          const map = worldMapSearch.map;
          const world = L.latLngBounds([-85, -180], [85, 180]);
          return {
            worldCopyJump: map.options.worldCopyJump,
            minZoom: map.getMinZoom(),
            zoom: map.getZoom(),
            center: map.getCenter(),
            wholeWorldVisible: map.getBounds().contains(world),
            maxBounds: map.options.maxBounds
          };
        }""")
        assert map_options["worldCopyJump"] is False, map_options
        assert map_options["zoom"] >= map_options["minZoom"], map_options
        assert map_options["wholeWorldVisible"] is True, map_options
        assert abs(map_options["center"]["lat"]) < 1 and abs(map_options["center"]["lng"]) < 1, map_options
        assert map_options["maxBounds"] is not None, map_options
        print(f"world view: zoom {map_options['zoom']} (min {map_options['minZoom']}), "
              f"center {map_options['center']['lat']:.1f},{map_options['center']['lng']:.1f}, "
              f"whole world visible: {map_options['wholeWorldVisible']}")

        # Country labels are opt-in; capitals remain visible by default.
        default_label_count = page.locator(".country-label").count()
        capital_count = page.locator(".capital-marker").count()
        assert default_label_count == 0, default_label_count
        assert capital_count >= 200, capital_count
        page.evaluate("() => worldMapSearch.map.addLayer(worldMapSearch.state.countryLabels)")
        label_count = page.locator(".country-label").count()
        print(f"country labels (toggled on): {label_count}, capital markers: {capital_count}")
        assert label_count >= 200, label_count
        page.evaluate("() => worldMapSearch.map.removeLayer(worldMapSearch.state.countryLabels)")

        page.fill("#q", "Tirupati")
        page.wait_for_function("() => !document.querySelector('#suggestions').hidden && document.querySelectorAll('.suggestion').length > 0", timeout=10000)
        page.keyboard.press("Enter")
        page.wait_for_selector(".leaflet-marker-icon", timeout=10000)
        popup = page.locator(".leaflet-popup-content").inner_text(timeout=10000)
        print("popup:", popup.replace("\n", " | ").encode("ascii", "backslashreplace").decode("ascii"))
        assert "Tirupati" in popup
        assert not errors, errors
        browser.close()
    print("browser smoke test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
