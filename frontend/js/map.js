/**
 * DengueGuard BD — Leaflet.js Interactive Map Module (Official ADM1 GeoJSON)
 * Uses consistent health-tech risk colors, hover highlights, citizen pin toggle, and reset view.
 */

window.DengueGuardMap = (() => {
  let heroMap = null;
  let fullMap = null;
  let divisionLayer = null;
  let reportsLayer = null;
  let cachedPayload = null;
  let featureLayerById = {};
  let currentFilter = "All";
  let currentSearch = "";
  let showCitizenPins = true;

  const TIER_COLORS = {
    "Very High": "#DC2626",
    High: "#EA580C",
    Moderate: "#D97706",
    Low: "#16A34A",
    Unavailable: "#94A3B8",
  };

  function badgeClass(tier) {
    return "risk-" + String(tier || "low").toLowerCase().replace(/\s+/g, "-");
  }

  function escapeHtml(val) {
    return String(val || "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  async function ensureMapData(forceReload = false) {
    if (cachedPayload && !forceReload) return cachedPayload;
    const res = await fetch("/api/map/divisions");
    if (!res.ok) throw new Error("Failed to load Bangladesh division boundaries.");
    cachedPayload = await res.json();
    return cachedPayload;
  }

  async function initHeroMap() {
    const el = document.getElementById("hero-map-preview");
    if (!el || heroMap) return;

    heroMap = L.map(el, {
      zoomControl: false,
      attributionControl: false,
      scrollWheelZoom: false,
    }).setView([23.685, 90.3563], 6.4);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
    }).addTo(heroMap);

    try {
      const payload = await ensureMapData();
      if (payload.geojson) {
        L.geoJSON(payload.geojson, {
          style: (feature) => {
            const tier = feature.properties?.observed_burden_tier || "Low";
            return {
              color: "#FFFFFF",
              weight: 1.4,
              fillColor: TIER_COLORS[tier] || "#2563EB",
              fillOpacity: 0.65,
            };
          },
          onEachFeature: (feature, layer) => {
            const p = feature.properties || {};
            layer.bindTooltip(
              `${p.division_name}: ${p.dengue_cases_cumulative?.toLocaleString() ?? 0} cases (${p.observed_burden_tier})`
            );
          },
        }).addTo(heroMap);
      }
    } catch (err) {
      console.warn("Hero map data unavailable:", err);
    }
  }

  async function initFullMap(forceReload = false) {
    const el = document.getElementById("full-map");
    if (!el) return;

    if (!fullMap) {
      fullMap = L.map(el).setView([23.685, 90.3563], 7);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(fullMap);
      divisionLayer = L.layerGroup().addTo(fullMap);
      reportsLayer = L.layerGroup().addTo(fullMap);
    }

    try {
      await ensureMapData(forceReload);
      renderMapFeatures();
    } catch (err) {
      const panel = document.getElementById("map-selected-panel");
      if (panel) {
        panel.innerHTML = `<div class="emergency-box"><strong>Map Data Unavailable:</strong> ${escapeHtml(err.message)}</div>`;
      }
    }
    setTimeout(() => fullMap.invalidateSize(), 120);
  }

  function renderMapFeatures() {
    if (!cachedPayload || !divisionLayer || !reportsLayer) return;
    divisionLayer.clearLayers();
    reportsLayer.clearLayers();
    featureLayerById = {};

    const geo = cachedPayload.geojson;
    const divisions = cachedPayload.divisions || [];
    const reports = cachedPayload.community_reports || [];

    const filteredDivs = divisions.filter((d) => {
      const matchTier = currentFilter === "All" || d.observed_burden_tier === currentFilter;
      const q = currentSearch.trim().toLowerCase();
      const matchText = !q || d.division.toLowerCase().includes(q);
      return matchTier && matchText;
    });
    const allowedNames = new Set(filteredDivs.map((d) => d.division));

    if (geo) {
      L.geoJSON(geo, {
        style: (feature) => {
          const p = feature.properties || {};
          const visible = allowedNames.has(p.division_name);
          const color = TIER_COLORS[p.observed_burden_tier] || "#94A3B8";
          return {
            color: visible ? "#10243A" : "#CBD5E1",
            weight: visible ? 1.6 : 0.8,
            fillColor: visible ? color : "#E2E8F0",
            fillOpacity: visible ? 0.56 : 0.18,
          };
        },
        onEachFeature: (feature, layer) => {
          const p = feature.properties || {};
          const divRecord = divisions.find((d) => d.division === p.division_name);
          if (!divRecord) return;

          featureLayerById[divRecord.division_id] = { layer, record: divRecord };

          layer.on("mouseover", () => {
            if (allowedNames.has(p.division_name)) {
              layer.setStyle({ weight: 2.6, fillOpacity: 0.7 });
            }
          });
          layer.on("mouseout", () => {
            layer.setStyle({
              weight: allowedNames.has(p.division_name) ? 1.6 : 0.8,
              fillOpacity: allowedNames.has(p.division_name) ? 0.56 : 0.18,
            });
          });

          const popupHtml = `
            <div style="min-width:225px;font-family:Inter,sans-serif;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
                <strong style="font-size:14px;color:#10243A;">${escapeHtml(divRecord.division)} Division</strong>
                <span class="risk-pill ${badgeClass(divRecord.observed_burden_tier)}">${escapeHtml(divRecord.observed_burden_tier)}</span>
              </div>
              <div style="font-size:12px;color:#64748B;margin-bottom:8px;">
                Official DGHS 2026 YTD (Jan 1 – Jun 3)
              </div>
              <div style="font-size:12px;line-height:1.6;margin-bottom:10px;color:#0F172A;">
                • Admitted Cases: <strong>${Number(divRecord.dengue_cases_cumulative).toLocaleString()}</strong><br/>
                • Deaths: <strong>${divRecord.dengue_deaths_cumulative}</strong> (CFR: ${divRecord.cfr_pct}%)<br/>
                • Incidence: <strong>${divRecord.incidence_per_100k}</strong> / 100k<br/>
                • Citizen Reports (DB): <strong>${p.community_reports_count ?? 0}</strong>
              </div>
              <button
                onclick="window.DengueGuardApp.openWeatherForDistrict('${divRecord.division_id}')"
                style="width:100%;padding:7px 10px;border:none;border-radius:8px;background:#2563EB;color:#fff;font-weight:600;font-size:12px;cursor:pointer;"
              >
                Inspect NASA POWER Weather
              </button>
            </div>
          `;

          layer.bindPopup(popupHtml);
          layer.on("click", () => updateMapSideCard(divRecord, p.community_reports_count ?? 0));
        },
      }).addTo(divisionLayer);
    }

    if (showCitizenPins) {
      reports.forEach((r) => {
        if (!r.latitude || !r.longitude) return;
        if (!allowedNames.has(r.division)) return;
        L.circleMarker([r.latitude, r.longitude], {
          radius: 7,
          color: "#FFFFFF",
          weight: 2,
          fillColor: "#2563EB",
          fillOpacity: 0.95,
        })
          .bindPopup(
            `<strong>Citizen Report (${escapeHtml(r.report_code)})</strong><br/>` +
              `${escapeHtml(r.division)} — ${escapeHtml(r.address)}<br/>` +
              `Category: ${escapeHtml(r.category)}<br/>Status: <strong>${escapeHtml(r.status)}</strong>`
          )
          .addTo(reportsLayer);
      });
    }

    const countEl = document.getElementById("map-visible-count");
    if (countEl) {
      countEl.textContent = `${filteredDivs.length} of ${divisions.length} divisions · ${reports.length} report(s)`;
    }

    if (filteredDivs.length > 0) {
      const first = filteredDivs[0];
      const repCount = reports.filter((r) => r.division === first.division).length;
      updateMapSideCard(first, repCount);
    } else {
      const panel = document.getElementById("map-selected-panel");
      if (panel) {
        const searchLabel = currentSearch.trim() ? ` matching "${escapeHtml(currentSearch.trim())}"` : "";
        const tierLabel = currentFilter === "All" ? "all tiers" : `${escapeHtml(currentFilter)} tier`;
        panel.innerHTML = `
          <div class="empty-state-box">
            <strong>No divisions match the active filter</strong>
            <span class="card-sub">Zero ADM1 divisions matched ${tierLabel}${searchLabel}. Reset filters to restore all 8 Bangladesh divisions.</span>
            <div class="state-actions">
              <button type="button" class="btn btn-blue btn-sm" onclick="window.DengueGuardMap.resetView()">Reset Map Filters</button>
            </div>
          </div>
        `;
      }
    }
  }

  function updateMapSideCard(d, reportCount) {
    const panel = document.getElementById("map-selected-panel");
    if (!panel) return;
    panel.innerHTML = `
      <div class="map-inspector-head">
        <div>
          <h3 class="map-inspector-title">${escapeHtml(d.division)} Division</h3>
          <span class="card-sub">DGHS 2026 YTD (Jan 1 – Jun 3, 2026)</span>
        </div>
        <span class="risk-pill ${badgeClass(d.observed_burden_tier)}">${escapeHtml(d.observed_burden_tier)}</span>
      </div>
      <div class="map-metric-grid tabular-nums">
        <div class="map-metric-cell">
          <span class="map-metric-label">Admitted Cases</span>
          <strong class="map-metric-val">${Number(d.dengue_cases_cumulative).toLocaleString()}</strong>
        </div>
        <div class="map-metric-cell">
          <span class="map-metric-label">Reported Deaths</span>
          <strong class="map-metric-val">${d.dengue_deaths_cumulative}</strong>
        </div>
        <div class="map-metric-cell">
          <span class="map-metric-label">Case Fatality (CFR)</span>
          <strong class="map-metric-val">${d.cfr_pct}%</strong>
        </div>
        <div class="map-metric-cell">
          <span class="map-metric-label">Incidence / 100k</span>
          <strong class="map-metric-val">${d.incidence_per_100k}</strong>
        </div>
      </div>
      <div class="map-submeta-row tabular-nums">
        <span><strong>BBS 2022 Pop:</strong> ${Number(d.population || 0).toLocaleString()}</span>
        <span><strong>Citizen Reports:</strong> ${reportCount}</span>
      </div>
      <div class="map-granularity-note">
        <strong>Geographic Granularity:</strong> Division-level (ADM1) only. District-level (ADM2) historical series is unavailable in the verified DGHS dataset.
      </div>
      <div class="map-inspector-actions">
        <button type="button" class="btn btn-blue btn-sm" onclick="window.DengueGuardApp.openWeatherForDistrict('${d.division_id}')">Inspect Weather</button>
        <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardApp.openAiForDistrict('${d.division_id}')">Forecast Readiness</button>
        <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardApp.navigateTo('reports')">Report Hazard</button>
      </div>
    `;
  }

  function setFilter(level) {
    currentFilter = level;
    renderMapFeatures();
  }

  function setSearch(query) {
    currentSearch = query;
    renderMapFeatures();
  }

  function setShowCitizenPins(flag) {
    showCitizenPins = Boolean(flag);
    renderMapFeatures();
  }

  function resetView() {
    if (!fullMap) return;
    currentFilter = "All";
    currentSearch = "";
    const mapSearch = document.getElementById("map-search-input");
    if (mapSearch) mapSearch.value = "";
    document.querySelectorAll("[data-map-filter]").forEach((b) => {
      b.classList.toggle("active", b.dataset.mapFilter === "All");
    });
    renderMapFeatures();
    fullMap.setView([23.685, 90.3563], 7, { animate: true });
  }

  function focusDivision(id) {
    if (!fullMap) return;
    currentFilter = "All";
    currentSearch = "";
    renderMapFeatures();
    const entry = featureLayerById[id];
    if (entry) {
      fullMap.fitBounds(entry.layer.getBounds(), { padding: [24, 24] });
      entry.layer.openPopup();
      const repCount = (cachedPayload?.community_reports || []).filter(
        (r) => r.division === entry.record.division
      ).length;
      updateMapSideCard(entry.record, repCount);
    }
  }

  function invalidateAll() {
    if (heroMap) heroMap.invalidateSize();
    if (fullMap) fullMap.invalidateSize();
  }

  return {
    initHeroMap,
    initFullMap,
    setFilter,
    setSearch,
    setShowCitizenPins,
    resetView,
    focusDivision,
    invalidateAll,
  };
})();
