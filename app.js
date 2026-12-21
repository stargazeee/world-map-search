/* global L, MiniSearch */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const input = $('#q');
  const list = $('#suggestions');
  const status = $('#status');
  const TYPE_ICON = { country: '🌐', city: '📍', admin1: '🏛️', admin2: '🗺️' };
  const TYPE_NAME = { country: 'Country', city: 'City', admin1: 'State / Province', admin2: 'District' };
  const TYPE_PRIORITY = { country: 0, city: 1, admin1: 2, admin2: 3 };
  const TYPE_ZOOM = { country: 5, city: 12, admin1: 7, admin2: 9 };

  const state = {
    places: new Map(),
    countries: [],
    index: null,
    ready: false,
    active: -1,
    options: [],
    marker: null,
    boundary: null,
    highlight: null,
    countryLabels: null,
    capitals: null,
    boundaryToken: 0,
    theme: localStorage.getItem('wms-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
  };

  function setStatus(message) {
    status.textContent = message || '';
  }

  // ---- map ----------------------------------------------------------------
  // Keep exactly one world copy. The minimum zoom is the largest quarter-step
  // at which the whole world still fits inside the viewport (letterboxed on the
  // long axis), so zooming out always shows the entire map.
  function worldFitZoom() {
    const element = document.getElementById('map');
    const width = element.clientWidth || window.innerWidth;
    const height = element.clientHeight || window.innerHeight - 52;
    const exact = Math.log2(Math.min(width, height) / 256);
    return Math.max(0, Math.floor(exact * 4) / 4);
  }
  const map = L.map('map', {
    minZoom: 0,
    maxZoom: 19,
    zoomSnap: 0.25,
    zoomDelta: 0.25,
    worldCopyJump: false,
    maxBounds: [[-85, -180], [85, 180]],
    maxBoundsViscosity: 1.0
  });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19,
    noWrap: true
  }).addTo(map);

  function resetWorldView() {
    const zoom = worldFitZoom();
    map.setMinZoom(zoom);
    map.setView([0, 0], zoom, { animate: false });
  }
  resetWorldView();
  map.on('resize', () => {
    const minZoom = worldFitZoom();
    map.setMinZoom(minZoom);
    if (map.getZoom() < minZoom) map.setView([0, 0], minZoom, { animate: false });
  });

  // Country names are available in the layer control but hidden by default.
  state.countryLabels = L.layerGroup();
  state.capitals = L.layerGroup().addTo(map);
  L.control.layers(null, {
    'Country names': state.countryLabels,
    'Capitals': state.capitals
  }, { collapsed: false, position: 'topright' }).addTo(map);

  function applyTheme(theme) {
    state.theme = theme;
    document.body.classList.toggle('dark', theme === 'dark');
    localStorage.setItem('wms-theme', theme);
  }
  applyTheme(state.theme);
  $('#menu').addEventListener('click', () => applyTheme(state.theme === 'dark' ? 'light' : 'dark'));

  function addMapOverlays() {
    state.countryLabels.clearLayers();
    state.capitals.clearLayers();
    for (const country of state.countries) {
      const label = L.tooltip({
        permanent: true,
        direction: 'center',
        interactive: true,
        className: 'country-label',
        content: escapeHtml(country.name)
      }).setLatLng([country.lat, country.lon]);
      label.on('click', () => {
        const place = state.places.get(`C:${country.iso2}`);
        if (place) selectPlace(place);
      });
      label.addTo(state.countryLabels);

      if (country.capital_lat == null || country.capital_lon == null) continue;
      const marker = L.circleMarker([country.capital_lat, country.capital_lon], {
        radius: 5,
        color: '#6b4600',
        weight: 2,
        fillColor: '#ffd34d',
        fillOpacity: 1,
        className: 'capital-marker'
      });
      const title = `${country.flag || '★'} ${country.capital || 'Capital'} — ${country.name}`;
      marker.bindTooltip(escapeHtml(title), { direction: 'top', offset: [0, -6] });
      const capitalPlace = state.places.get(country.capital_id);
      if (capitalPlace) {
        marker.on('click', () => selectPlace(capitalPlace));
      } else {
        marker.bindPopup(`<b>★ ${escapeHtml(country.flag || '')} ${escapeHtml(country.capital || 'Capital')}</b><br>
          <span class="meta">Capital of ${escapeHtml(country.name)}</span>`);
      }
      marker.addTo(state.capitals);
    }
  }

  function clearHighlight() {
    state.boundaryToken += 1;
    if (state.boundary) map.removeLayer(state.boundary);
    if (state.highlight) map.removeLayer(state.highlight);
    state.boundary = null;
    state.highlight = null;
  }

  function drawBoundary(place) {
    clearHighlight();
    if (!place.boundary) return;
    const token = ++state.boundaryToken;
    const file = `data/processed/boundaries/${encodeURIComponent(place.boundary)}.geojson`;
    fetch(file)
      .then((r) => { if (!r.ok) throw new Error('no boundary'); return r.json(); })
      .then((geojson) => {
        if (token !== state.boundaryToken) return; // stale response
        const layer = L.geoJSON(geojson, {
          style: { color: '#1668c8', weight: 2, fillOpacity: 0.08 },
          filter: (feature) => {
            if (!place.admin2) return true;
            return (feature.properties.name || '') === place.admin2;
          },
          onEachFeature: (feature, layerRef) => {
            layerRef.bindTooltip(feature.properties.name || '', { sticky: true });
          }
        }).addTo(map);
        // Keep the most specific geometry visible above other features.
        layer.bringToBack();
        state.boundary = layer;
      })
      .catch(() => { /* boundaries are optional for places without a file */ });
  }

  function popupHtml(place) {
    const bits = [place.admin2, place.admin1, place.country].filter(Boolean);
    const population = place.population ? ` · ${Number(place.population).toLocaleString()} people` : '';
    return `<div class="place-popup">
      <b>${place.flag || ''} ${escapeHtml(place.name)}</b><br>
      <span class="meta">${TYPE_NAME[place.type]}${population}<br>
      ${escapeHtml(bits.join(', '))}<br>
      ${Number(place.lat).toFixed(5)}, ${Number(place.lon).toFixed(5)}</span>
    </div>`;
  }

  function selectPlace(place, updateHash = true) {
    if (!place) return;
    if (state.marker) map.removeLayer(state.marker);
    state.marker = L.marker([place.lat, place.lon]).addTo(map).bindPopup(popupHtml(place), { maxWidth: 320 });

    if (place.bbox && place.bbox.length === 4) {
      // bbox is [south, west, north, east]
      const bounds = [[place.bbox[0], place.bbox[1]], [place.bbox[2], place.bbox[3]]];
      map.flyToBounds(bounds, { maxZoom: TYPE_ZOOM[place.type] || 10, padding: [40, 40], duration: 1 });
    } else {
      map.flyTo([place.lat, place.lon], TYPE_ZOOM[place.type] || 10, { duration: 1 });
    }
    // Open immediately as well as on moveend; some browsers suppress moveend
    // when the destination is already in view.
    state.marker.openPopup();
    map.once('moveend', () => state.marker.openPopup());
    drawBoundary(place);
    setStatus(`${TYPE_NAME[place.type]}: ${place.name}`);
    input.value = place.name;
    hideSuggestions();
    if (updateHash) history.replaceState(null, '', `#q=${encodeURIComponent(place.name)}`);
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ---- search -------------------------------------------------------------
  const searchOptions = {
    fields: ['name', 'ascii_name', 'alt_names', 'hierarchy'],
    idField: 'id',
    tokenize: (text) => text.toLowerCase().split(/[^\w]+/).filter((term) => term.length >= 2),
    processTerm: (term) => term.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase(),
    searchOptions: {
      boostDocument: () => 1, // required by MiniSearch 7 deserialisation
      boost: { name: 5, ascii_name: 4, alt_names: 2, hierarchy: 1 },
      prefix: true,
      fuzzy: 0.2,
      combineWith: 'and'
    }
  };

  function hierarchy(p) {
    return [p.country, p.admin1, p.admin2].filter(Boolean).join(', ');
  }

  function rankResults(query, results) {
    const needle = query.trim().toLowerCase();
    const foldedNeedle = needle.normalize('NFKD').replace(/[\u0300-\u036f]/g, '');
    return results
      .map((result) => {
        const place = state.places.get(result.id);
        if (!place) return null;
        const name = String(place.name).toLowerCase();
        const exact = name === needle || name === foldedNeedle;
        const starts = name.startsWith(needle) || name.startsWith(foldedNeedle);
        return {
          place,
          score: result.score + (exact ? 1e7 : starts ? 1e5 : 0)
            - TYPE_PRIORITY[place.type] * 5000
            + Math.log10(1 + (place.population || 0)) * 20
        };
      })
      .filter(Boolean)
      .sort((a, b) => b.score - a.score);
  }

  function search(query, limit = 8) {
    if (!state.index || !query.trim()) return [];
    const results = state.index.search(query, searchOptions.searchOptions);
    const ranked = rankResults(query, results);
    const seen = new Set();
    const out = [];
    for (const item of ranked) {
      const key = `${item.place.name}|${item.place.type}|${item.place.country}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(item);
      if (out.length >= limit) break;
    }
    return out;
  }

  function renderSuggestions(items) {
    list.innerHTML = '';
    state.options = items;
    state.active = -1;
    if (!items.length) {
      const div = document.createElement('div');
      div.className = 'no-results';
      div.textContent = 'No matching places found';
      list.appendChild(div);
    } else {
      items.forEach((item, index) => {
        const div = document.createElement('div');
        div.className = 'suggestion';
        div.id = `suggestion-${index}`;
        div.setAttribute('role', 'option');
        div.setAttribute('aria-selected', 'false');
        div.innerHTML = `<span class="icon">${TYPE_ICON[item.place.type] || '•'}</span>
          <span class="line"><span class="name">${escapeHtml(item.place.name)}</span><br>
          <span class="context">${escapeHtml(hierarchy(item.place))}</span></span>
          ${item.place.population ? `<span class="pop">${TYPE_NAME[item.place.type]}</span>` : ''}`;
        div.addEventListener('mousedown', (event) => {
          event.preventDefault();
          selectPlace(item.place);
        });
        list.appendChild(div);
      });
    }
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  function hideSuggestions() {
    list.hidden = true;
    list.innerHTML = '';
    input.setAttribute('aria-expanded', 'false');
    state.options = [];
    state.active = -1;
  }

  function setActive(index) {
    const nodes = [...list.querySelectorAll('.suggestion')];
    if (!nodes.length) return;
    state.active = (index + nodes.length) % nodes.length;
    nodes.forEach((node, i) => {
      const active = i === state.active;
      node.classList.toggle('active', active);
      node.setAttribute('aria-selected', String(active));
    });
    nodes[state.active].scrollIntoView({ block: 'nearest' });
    input.setAttribute('aria-activedescendant', `suggestion-${state.active}`);
  }

  let debounceTimer;
  function onInput() {
    clearTimeout(debounceTimer);
    if (!state.ready) return;
    const query = input.value.trim();
    if (!query) { hideSuggestions(); return; }
    debounceTimer = setTimeout(() => renderSuggestions(search(query)), 180);
  }

  input.addEventListener('input', onInput);
  input.addEventListener('focus', () => { if (input.value.trim() && state.ready) renderSuggestions(search(input.value.trim())); });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive(state.active + 1); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); setActive(state.active - 1); }
    else if (event.key === 'Enter') {
      event.preventDefault();
      if (state.active >= 0 && state.options[state.active]) selectPlace(state.options[state.active].place);
      else {
        const best = search(input.value.trim(), 1)[0];
        if (best) selectPlace(best.place);
        else setStatus('No matching places found');
      }
    } else if (event.key === 'Escape') { hideSuggestions(); }
  });

  document.addEventListener('click', (event) => {
    if (!event.target.closest('#search-wrap')) hideSuggestions();
  });

  $('#go').addEventListener('click', () => {
    const best = search(input.value.trim(), 1)[0];
    if (best) selectPlace(best.place);
    else setStatus(input.value.trim() ? 'No matching places found' : 'Type a place name first');
  });

  $('#clear').addEventListener('click', () => {
    input.value = '';
    hideSuggestions();
    if (state.marker) map.removeLayer(state.marker);
    state.marker = null;
    clearHighlight();
    resetWorldView();
    history.replaceState(null, '', location.pathname);
    setStatus('Map reset');
  });

  $('#locate').addEventListener('click', () => {
    if (!navigator.geolocation) { setStatus('Geolocation is not available in this browser'); return; }
    setStatus('Locating…');
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const lat = coords.latitude, lon = coords.longitude;
        if (state.marker) map.removeLayer(state.marker);
        clearHighlight();
        state.marker = L.marker([lat, lon]).addTo(map)
          .bindPopup(`<b>You are here</b><br>${lat.toFixed(5)}, ${lon.toFixed(5)}`).openPopup();
        map.flyTo([lat, lon], 11, { duration: 1 });
        setStatus('Located you');
      },
      () => setStatus('Location permission denied or unavailable'),
      { enableHighAccuracy: false, timeout: 8000 }
    );
  });

  // ---- reverse lookup (nearest indexed place) -----------------------------
  let nearestTimer;
  map.on('click', (event) => {
    clearTimeout(nearestTimer);
    if (!state.ready) return;
    const { lat, lng } = event.latlng;
    nearestTimer = setTimeout(() => {
      let best = null;
      let bestDistance = Infinity;
      for (const place of state.places.values()) {
        const dLat = place.lat - lat;
        const dLon = (place.lon - lng) * Math.cos(lat * Math.PI / 180);
        const distance = dLat * dLat + dLon * dLon;
        if (distance < bestDistance) { bestDistance = distance; best = place; }
      }
      if (best) setStatus(`Nearest: ${best.name} (${TYPE_NAME[best.type]}, ${hierarchy(best)})`);
    }, 60);
  });

  // ---- load data and restore hash -----------------------------------------
  function restoreFromHash() {
    const match = location.hash.match(/q=([^&]+)/);
    if (!match) return;
    const query = decodeURIComponent(match[1]);
    input.value = query;
    const best = search(query, 1)[0];
    if (best) {
      selectPlace(best.place, false);
      setStatus(`Restored: ${best.place.name}`);
    } else {
      setStatus(`No saved place found for “${query}”`);
    }
  }

  async function loadData() {
    setStatus('Loading local search data…');
    try {
      const [countriesResponse, placesResponse, indexResponse] = await Promise.all([
        fetch('data/processed/countries.json'),
        fetch('data/processed/places.json'),
        fetch('data/processed/search-index.json')
      ]);
      if (!countriesResponse.ok || !placesResponse.ok || !indexResponse.ok) {
        throw new Error('data files missing — run python scripts/build_data.py');
      }
      const countries = await countriesResponse.json();
      const places = await placesResponse.json();
      const indexJson = await indexResponse.json();
      for (const place of places) state.places.set(place.id, place);
      state.countries = countries;
      state.index = MiniSearch.loadJSON(JSON.stringify(indexJson), searchOptions);
      addMapOverlays();
      state.ready = true;
      setStatus(`Ready — ${places.length.toLocaleString()} places, ${countries.length} countries loaded`);
      restoreFromHash();
      setTimeout(() => setStatus(''), 2600);
    } catch (error) {
      setStatus(`Error: ${error.message}`);
    }
  }

  // Small read-only hook for automated smoke tests and debugging.
  window.worldMapSearch = { map, state };

  window.addEventListener('hashchange', restoreFromHash);
  loadData();
})();
