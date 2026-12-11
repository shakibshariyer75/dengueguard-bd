/**
 * DengueGuard BD — Dashboard & Feature Pages Controller
 * Preserves all Flask + SQLite + NASA POWER + ML audit endpoints while delivering
 * a refined SaaS UX with skeletons, toasts, and scope-switching.
 */

window.DengueGuardDashboard = (() => {
  const CHECKLIST_KEY = "dengueguard_checklist_v1";
  const DIVISIONS_LIST = [
    { id: "dhaka", name: "Dhaka" },
    { id: "chattogram", name: "Chattogram" },
    { id: "barishal", name: "Barishal" },
    { id: "khulna", name: "Khulna" },
    { id: "rajshahi", name: "Rajshahi" },
    { id: "mymensingh", name: "Mymensingh" },
    { id: "sylhet", name: "Sylhet" },
    { id: "rangpur", name: "Rangpur" },
  ];

  const PREVENTION_CHECKLIST = [
    { id: "chk-1", title: "Empty & scrub flowerpots, vases, and plant saucers", frequency: "Every 3 days" },
    { id: "chk-2", title: "Drain refrigerator drip trays & AC condenser buckets", frequency: "Weekly" },
    { id: "chk-3", title: "Cover rooftop water tanks and stored water drums tightly", frequency: "Always" },
    { id: "chk-4", title: "Clear leaves and plastic debris from balcony & roof drains", frequency: "Weekly" },
    { id: "chk-5", title: "Remove or invert discarded tires, coconut shells, and bottles", frequency: "Weekly" },
    { id: "chk-6", title: "Check construction puddles or yard depressions after rainfall", frequency: "After every rain" },
  ];

  let selectedWeatherDivisionId = "dhaka";
  let selectedMlScope = "division";
  let cachedMlReport = null;
  let cachedEwReport = null;
  let cachedCalibrationReport = null;
  let adminToken = null;
  let cachedReports = [];
  let cachedReportStatuses = [];
  let activeAlertFilter = "All";
  let cachedAdvisories = [];
  let lastAlertsFetchFailed = false;

  function skeletonLinesHtml(lines = 3) {
    const widths = ["w-md", "", "w-sm"];
    const bars = Array.from({ length: lines }, (_, idx) => {
      const cls = widths[idx % widths.length];
      return `<div class="skeleton-line ${cls}"></div>`;
    }).join("");
    return `<div class="skeleton-stack" aria-hidden="true">${bars}</div>`;
  }

  function focusReportForm() {
    const addr = document.getElementById("report-address") || document.getElementById("report-district");
    const form = document.getElementById("citizen-report-form");
    form?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    addr?.focus();
  }

  function badgeClass(level) {
    return "risk-" + String(level || "low").toLowerCase().replace(/\s+/g, "-");
  }

  function isSafeRasterDataUrl(val) {
    return /^data:image\/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/]+={0,2}$/i.test(String(val || "").trim());
  }

  function escapeHtml(val) {
    return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function getCheckedIds() {
    try {
      const saved = JSON.parse(localStorage.getItem(CHECKLIST_KEY));
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  }

  function populateSelectors() {
    const weatherSel = document.getElementById("weather-location-select");
    if (weatherSel && weatherSel.options.length === 0) {
      weatherSel.innerHTML = DIVISIONS_LIST.map(
        (d) => `<option value="${d.id}">${d.name} Division</option>`
      ).join("");
    }
    const repDiv = document.getElementById("report-district");
    if (repDiv && repDiv.options.length === 0) {
      repDiv.innerHTML = DIVISIONS_LIST.map(
        (d) => `<option value="${d.name}">${d.name}</option>`
      ).join("");
    }
    const forecastDiv = document.getElementById("live-forecast-division");
    if (forecastDiv && forecastDiv.options.length === 0) {
      forecastDiv.innerHTML = DIVISIONS_LIST.map(
        (d) => `<option value="${d.id}">${d.name} Division</option>`
      ).join("");
    }
  }

  // ---------------- Overview Dashboard ----------------
  async function renderOverview() {
    populateSelectors();
    const kpiIds = ["kpi-total-cases", "kpi-high-risk", "kpi-weather-risk", "kpi-community-reports"];
    kpiIds.forEach((id) => document.getElementById(id)?.classList.add("skeleton"));

    const weatherStrip = document.getElementById("overview-weather-strip");
    const recentReportsEl = document.getElementById("overview-recent-reports");
    const tbody = document.getElementById("district-ranking-body");
    const actEl = document.getElementById("recent-activity-list");

    if (weatherStrip) weatherStrip.innerHTML = skeletonLinesHtml(2);
    if (recentReportsEl) recentReportsEl.innerHTML = `<div class="activity-item">${skeletonLinesHtml(2)}</div>`;
    if (tbody) tbody.innerHTML = `<tr><td colspan="5">${skeletonLinesHtml(3)}</td></tr>`;
    if (actEl) actEl.innerHTML = `<div class="activity-item">${skeletonLinesHtml(3)}</div>`;

    try {
      const [dashRes, reportsRes, weatherRes] = await Promise.all([
        fetch("/api/dashboard"),
        fetch("/api/reports"),
        fetch("/api/weather?division=dhaka&days=14"),
      ]);

      kpiIds.forEach((id) => document.getElementById(id)?.classList.remove("skeleton"));
      if (!dashRes.ok) throw new Error("Failed to load dashboard data from Flask API.");
      const data = await dashRes.json();
      const s = data.summary || {};
      const divisions = data.divisions_2026 || [];
      const metadata = data.dataset_metadata || [];

      document.getElementById("kpi-total-cases").textContent = Number(
        s.total_2026_ytd_division_cases || 0
      ).toLocaleString();
      document.getElementById("kpi-high-risk").textContent = s.high_burden_divisions_count ?? 0;
      document.getElementById("kpi-weather-risk").textContent = `${s.total_2026_ytd_division_deaths ?? 0} Deaths`;
      document.getElementById("kpi-community-reports").textContent = s.community_reports_count ?? 0;
      document.getElementById("dashboard-last-updated").textContent =
        `Verified DGHS Surveillance Coverage: ${s.surveillance_coverage || "Unavailable"}`;

      // Weather snapshot strip in Overview
      if (weatherStrip) {
        if (weatherRes.ok) {
          const w = await weatherRes.json();
          if (w.available && w.summary) {
            weatherStrip.innerHTML = `
              <div class="overview-weather-head">
                <div>
                  <strong>Dhaka Weather (${escapeHtml(w.summary.latest_date)})</strong>
                  <div class="card-sub">${escapeHtml(w.source)}</div>
                </div>
                <div class="overview-weather-metrics tabular-nums">
                  <span class="overview-metric-pill"><strong>${w.summary.latest_temp_c.toFixed(1)}°C</strong> Temp</span>
                  <span class="overview-metric-pill"><strong>${w.summary.latest_humidity_pct.toFixed(0)}%</strong> RH</span>
                  <span class="overview-metric-pill"><strong>${w.summary.total_14d_rain_mm.toFixed(1)} mm</strong> 14d Rain</span>
                </div>
              </div>
            `;
          } else {
            weatherStrip.innerHTML = `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="card-sub">NASA POWER weather unavailable: ${escapeHtml(w.error || "No data")}</span>
                <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderOverview()">Retry</button>
              </div>
            `;
          }
        } else {
          weatherStrip.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <span class="card-sub">NASA POWER weather temporarily unavailable.</span>
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderOverview()">Retry</button>
            </div>
          `;
        }
      }

      // Recent community reports preview in Overview
      if (recentReportsEl) {
        if (reportsRes.ok) {
          const repData = await reportsRes.json();
          const reps = repData.reports || [];
          if (reps.length === 0) {
            recentReportsEl.innerHTML = `
              <div class="empty-state-box">
                <strong>No citizen reports submitted yet</strong>
                <span class="card-sub">Community breeding-site reports saved in the surveillance database appear here.</span>
                <div class="state-actions">
                  <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardApp.navigateTo('reports')">Submit Report</button>
                </div>
              </div>
            `;
          } else {
            recentReportsEl.innerHTML = reps
              .slice(0, 3)
              .map(
                (r) => `
                <div class="activity-item">
                  <span class="icon-box icon-blue" style="width:30px;height:30px;margin:0;flex-shrink:0;"><i data-lucide="map-pin" style="width:15px;height:15px;"></i></span>
                  <div style="flex:1;min-width:0;">
                    <div style="display:flex;justify-content:space-between;gap:6px;">
                      <strong>${escapeHtml(r.report_code)} · ${escapeHtml(r.division)}</strong>
                      <span class="demo-chip">${escapeHtml(r.status)}</span>
                    </div>
                    <div class="card-sub">${escapeHtml(r.category)} — ${escapeHtml(r.address)}</div>
                  </div>
                </div>
              `
              )
              .join("");
          }
        } else {
          recentReportsEl.innerHTML = `
            <div class="emergency-box">
              Could not load recent community reports.
              <div class="state-actions">
                <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderOverview()">Retry</button>
              </div>
            </div>
          `;
        }
      }

      // Division-wise Ranking Table
      if (tbody) {
        if (divisions.length === 0) {
          tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state-box"><strong>No division surveillance records loaded.</strong></div></td></tr>`;
        } else {
          tbody.innerHTML = divisions
            .map(
              (d, idx) => `
              <tr onclick="window.DengueGuardApp.openMapForDistrict('${d.division_id}')">
                <td class="tabular-nums"><span class="rank-badge">#${idx + 1}</span></td>
                <td>
                  <strong>${escapeHtml(d.division)} Division</strong><br/>
                  <span class="card-sub tabular-nums">Pop: ${Number(d.population).toLocaleString()}</span>
                </td>
                <td class="tabular-nums">
                  <strong>${Number(d.dengue_cases_cumulative).toLocaleString()}</strong> cases<br/>
                  <span class="card-sub">${d.dengue_deaths_cumulative} deaths (${d.cfr_pct}% CFR)</span>
                </td>
                <td class="tabular-nums"><strong>${d.incidence_per_100k}</strong> <span class="card-sub">/ 100k</span></td>
                <td><span class="risk-pill ${badgeClass(d.observed_burden_tier)}">${escapeHtml(d.observed_burden_tier)}</span></td>
              </tr>
            `
            )
            .join("");
        }
      }

      // Dataset Provenance & Audit List
      if (actEl) {
        if (metadata.length === 0) {
          actEl.innerHTML = `<div class="empty-state-box"><strong>No dataset provenance entries recorded yet.</strong></div>`;
        } else {
          actEl.innerHTML = metadata
            .map(
              (m) => `
              <div class="provenance-audit-item">
                <div class="provenance-audit-head">
                  <strong>${escapeHtml(m.dataset_key)}</strong>
                  <span class="demo-chip tabular-nums">${m.record_count} rows</span>
                </div>
                <div class="provenance-audit-meta tabular-nums">
                  <span>Range: <strong>${escapeHtml(m.date_range)}</strong></span>
                  <span>Missing: <strong>${m.missing_count}</strong></span>
                  <span>Dup: <strong>${m.duplicate_count}</strong></span>
                </div>
                <div class="card-sub">${escapeHtml(m.notes)}</div>
              </div>
            `
            )
            .join("");
        }
      }

      window.DengueGuardCharts.renderDashboardCharts(data);
      if (window.lucide) window.lucide.createIcons();
    } catch (err) {
      kpiIds.forEach((id) => {
        const el = document.getElementById(id);
        if (el) {
          el.classList.remove("skeleton");
          el.textContent = "—";
        }
      });
      document.getElementById("dashboard-last-updated").textContent = `Data unavailable: ${err.message}`;
      if (weatherStrip) {
        weatherStrip.innerHTML = `
          <div class="emergency-box">
            <strong>Dashboard Load Error:</strong> ${escapeHtml(err.message)}
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderOverview()">Retry Dashboard</button>
            </div>
          </div>
        `;
      }
      if (recentReportsEl) recentReportsEl.innerHTML = "";
      if (tbody) tbody.innerHTML = "";
      if (actEl) actEl.innerHTML = "";
    }
  }

  // ---------------- Weather Intelligence (NASA POWER) ----------------
  async function renderWeatherPage(divisionId, forceRefresh = false) {
    if (divisionId) selectedWeatherDivisionId = divisionId;
    populateSelectors();

    const sel = document.getElementById("weather-location-select");
    if (sel) sel.value = selectedWeatherDivisionId;

    const statusBox = document.getElementById("weather-status-banner");
    const labelEl = document.getElementById("weather-location-label");
    const tempEl = document.getElementById("weather-kpi-temp");
    const humEl = document.getElementById("weather-kpi-humidity");
    const rainEl = document.getElementById("weather-kpi-rain");
    const tempFoot = document.getElementById("weather-kpi-temp-foot");
    const humFoot = document.getElementById("weather-kpi-hum-foot");
    const rainFoot = document.getElementById("weather-kpi-rain-foot");

    labelEl.textContent = "Fetching NASA POWER daily weather observations...";
    [tempEl, humEl, rainEl].forEach((el) => el?.classList.add("skeleton"));
    if (statusBox) {
      statusBox.className = "weather-status-banner";
      statusBox.classList.remove("hidden");
      statusBox.innerHTML = skeletonLinesHtml(2);
    }

    try {
      const url = `/api/weather?division=${encodeURIComponent(selectedWeatherDivisionId)}&days=30${forceRefresh ? "&refresh=1" : ""}`;
      const res = await fetch(url);
      const data = await res.json();

      [tempEl, humEl, rainEl].forEach((el) => el?.classList.remove("skeleton"));

      if (!res.ok || !data.available) {
        tempEl.textContent = "Unavailable";
        humEl.textContent = "Unavailable";
        rainEl.textContent = "Unavailable";
        if (tempFoot) tempFoot.textContent = "No valid T2M reading available";
        if (humFoot) humFoot.textContent = "No valid RH2M reading available";
        if (rainFoot) rainFoot.textContent = "No valid precipitation accumulation";
        labelEl.textContent = data.error || "NASA POWER weather data is currently unavailable.";
        if (statusBox) {
          statusBox.className = "emergency-box";
          statusBox.classList.remove("hidden");
          statusBox.innerHTML = `
            <strong>Weather Data Unavailable:</strong> ${escapeHtml(data.error || "Upstream API unreachable.")}
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderWeatherPage(null, true)">Retry NASA POWER</button>
            </div>
          `;
        }
        window.DengueGuardCharts.renderWeatherCharts(null);
        return;
      }

      const sum = data.summary;
      const validDays = Array.isArray(data.daily) ? data.daily.length : 0;
      const coords = data.division?.lat !== undefined && data.division?.lon !== undefined
        ? `${Number(data.division.lat).toFixed(2)}°N, ${Number(data.division.lon).toFixed(2)}°E`
        : "Division centroid";

      if (statusBox) {
        statusBox.className = "weather-status-banner is-ready";
        statusBox.classList.remove("hidden");
        statusBox.innerHTML = `
          <div class="weather-status-grid">
            <div><span class="weather-status-label">Station Coordinate</span><strong>${escapeHtml(data.division.name)} (${escapeHtml(coords)})</strong></div>
            <div><span class="weather-status-label">Observation Window</span><strong>${escapeHtml(data.date_range)}</strong></div>
            <div><span class="weather-status-label">Valid Processed Days</span><strong>${validDays} days (-999 excluded)</strong></div>
            <div><span class="weather-status-label">Data Source &amp; Cache</span><strong>${escapeHtml(data.source)} · ${data.from_cache ? "Cached" : "Live Fetch"}</strong></div>
          </div>
        `;
      }

      tempEl.textContent = `${sum.latest_temp_c.toFixed(1)} °C`;
      humEl.textContent = `${sum.latest_humidity_pct.toFixed(1)}%`;
      rainEl.textContent = `${sum.total_14d_rain_mm.toFixed(1)} mm`;
      if (tempFoot) tempFoot.textContent = `Latest valid date: ${sum.latest_date} · 2m air temp`;
      if (humFoot) humFoot.textContent = `Latest valid date: ${sum.latest_date} · Relative humidity`;
      if (rainFoot) rainFoot.textContent = `Trailing 14 valid days through ${sum.latest_date}`;
      labelEl.textContent =
        `${data.division.name} Division · ${data.source} (${data.date_range})${data.from_cache ? " · Cached" : " · Live Fetch"}`;

      window.DengueGuardCharts.renderWeatherCharts(data);
      if (forceRefresh) {
        window.DengueGuardApp.showToast(`Refreshed NASA POWER weather for ${data.division.name}`);
      }
    } catch (err) {
      [tempEl, humEl, rainEl].forEach((el) => {
        if (el) {
          el.classList.remove("skeleton");
          el.textContent = "Unavailable";
        }
      });
      if (tempFoot) tempFoot.textContent = "NASA POWER request failed";
      if (humFoot) humFoot.textContent = "NASA POWER request failed";
      if (rainFoot) rainFoot.textContent = "NASA POWER request failed";
      labelEl.textContent = `Weather request failed: ${err.message}`;
      if (statusBox) {
        statusBox.className = "emergency-box";
        statusBox.classList.remove("hidden");
        statusBox.innerHTML = `
          <strong>Weather Request Failed:</strong> ${escapeHtml(err.message)}
          <div class="state-actions">
            <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderWeatherPage(null, true)">Retry NASA POWER</button>
          </div>
        `;
      }
    }
  }

  // ---------------- ML Risk Analysis (Chronological Benchmarks, Calibration & Safety Gates) ----------------
  function setMlScope(scope) {
    const valid = ["division", "national", "ew_2w", "ew_3w", "ew_4w"];
    selectedMlScope = valid.includes(scope) ? scope : "division";
    renderMlPage();
  }

  async function checkLiveForecast() {
    populateSelectors();
    const box = document.getElementById("live-forecast-status-box");
    const divSel = document.getElementById("live-forecast-division");
    const horSel = document.getElementById("live-forecast-horizon");
    if (!box) return;

    const divId = divSel?.value || "dhaka";
    const horizon = Number(horSel?.value || 2);
    box.innerHTML = `<div class="factor-row">${skeletonLinesHtml(2)}</div>`;

    try {
      const res = await fetch(
        `/api/forecast?division=${encodeURIComponent(divId)}&horizon=${encodeURIComponent(horizon)}`
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const gates = data.gates || {};
      const gateDefinitions = [
        ["model_supported", "Horizon Artifact"],
        ["calibration_acceptable", "Calibration OK"],
        ["current_data_available", "Current Weekly CSV (>=4 wks)"],
        ["observation_recent", "Observation Fresh (<=21d)"],
        ["weather_features_available", "NASA POWER Aligned"],
        ["schema_valid", "Feature Schema Valid"],
      ];
      const passedCount = gateDefinitions.filter(([k]) => Boolean(gates[k])).length;

      const gateStepsHtml = gateDefinitions
        .map(([k, label], idx) => {
          const ok = Boolean(gates[k]);
          return `
            <li class="safety-gate-step ${ok ? "is-pass" : "is-blocked"}">
              <div class="gate-step-head">
                <span class="gate-step-num">${idx + 1}</span>
                <span class="gate-step-label">${escapeHtml(label)}</span>
              </div>
              <span class="gate-step-state ${ok ? "is-pass" : "is-blocked"}">${ok ? "PASS" : "BLOCKED"}</span>
            </li>
          `;
        })
        .join("");

      if (!data.forecast_available) {
        const reasonsHtml = (data.reasons || [])
          .map((r) => `<li>${escapeHtml(r)}</li>`)
          .join("");
        box.innerHTML = `
          <div class="forecast-status-banner is-blocked">
            <div class="forecast-status-head">
              <div>
                <div class="forecast-status-kicker">Operational Status · ${passedCount}/6 Safety Gates Passed</div>
                <div class="forecast-status-title">Live Forecast Disabled — ${escapeHtml(data.division?.name || divId)} (${horizon}-Week Horizon)</div>
              </div>
              <span class="demo-chip chip-critical">Safety-Gated Unavailable State</span>
            </div>
            <ol class="safety-gates-stepper">${gateStepsHtml}</ol>
            <ul class="forecast-reasons-list">${reasonsHtml}</ul>
          </div>
        `;
      } else {
        const pct = (Number(data.predicted_outbreak_probability || 0) * 100).toFixed(1);
        const tier = data.predicted_risk_tier || "Low";
        const tierChip = tier === "High" ? "chip-critical" : tier === "Moderate" ? "chip-high" : "chip-teal";
        box.innerHTML = `
          <div class="forecast-status-banner is-ready">
            <div class="forecast-status-head">
              <div>
                <div class="forecast-status-kicker">Operational Status · 6/6 Safety Gates Passed</div>
                <div class="forecast-status-title">${escapeHtml(data.division?.name || divId)} ${horizon}-Week Forward Outbreak Probability: ${pct}%</div>
              </div>
              <span class="demo-chip ${tierChip}">${escapeHtml(tier)} Risk · ${escapeHtml(data.prediction_kind || "Calibrated Forward Forecast")}</span>
            </div>
            <ol class="safety-gates-stepper">${gateStepsHtml}</ol>
            <div class="forecast-status-meta">
              Last Validated Week: <strong>${escapeHtml(data.last_observation_week)}</strong> (${escapeHtml(data.last_observation_date)}) ·
              Weekly Threshold: &gt;=${escapeHtml(data.threshold_cases)} cases ·
              Method: ${escapeHtml(data.calibration_metadata?.method || "")} (2024 Holdout Brier: ${escapeHtml(data.calibration_metadata?.holdout_brier_score)})
            </div>
          </div>
        `;
      }
    } catch (err) {
      box.innerHTML = `
        <div class="emergency-box">
          <strong>Safety-Gate Check Failed:</strong> ${escapeHtml(err.message)}
          <div class="state-actions">
            <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.checkLiveForecast()">Retry Forecast Check</button>
          </div>
        </div>
      `;
    }
  }

  async function renderCalibrationSection() {
    const listEl = document.getElementById("calibration-artifacts-list");
    const subEl = document.getElementById("calibration-summary-sub");
    if (listEl && !cachedCalibrationReport) {
      listEl.innerHTML = `<div class="factor-row">${skeletonLinesHtml(3)}</div>`;
    }
    try {
      if (!cachedCalibrationReport) {
        const res = await fetch("/api/calibration");
        if (!res.ok) throw new Error("Calibration report not found.");
        cachedCalibrationReport = await res.json();
      }

      const cal = cachedCalibrationReport;
      const horizons = cal.horizons || {};
      const activeHKey =
        selectedMlScope === "ew_3w"
          ? "3w_ahead"
          : selectedMlScope === "ew_4w"
            ? "4w_ahead"
            : "2w_ahead";
      const activeHData = horizons[activeHKey] || horizons["2w_ahead"];

      if (activeHData) {
        window.DengueGuardCharts.renderCalibrationChart(activeHData);
        if (subEl) {
          subEl.textContent = `${activeHData.horizon_weeks}-Week Horizon · Threshold >=${activeHData.threshold} weekly cases · ${activeHData.calibration_metadata?.calibrated_on || ""}`;
        }
      }

      if (listEl) {
        const cards = Object.entries(horizons).map(([hKey, h]) => {
          const meta = h.calibration_metadata || {};
          const h24 = meta.holdout_2024 || {};
          const raw = h24.raw_rf || {};
          const sig = h24.calibrated_sigmoid_rf || {};
          const iso = h24.calibrated_isotonic_rf || {};
          const limNote = (meta.limitations && meta.limitations[0]) || "";
          return `
            <div class="ai-artifact-card ${activeHKey === hKey ? "is-active" : ""}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong>${escapeHtml(h.horizon_weeks)}-Week Model</strong>
                <span class="demo-chip ${meta.calibration_acceptable ? "chip-teal" : "chip-critical"}">
                  ${meta.calibration_acceptable ? "Calibration Acceptable" : "Calibration Rejected"}
                </span>
              </div>
              <div class="card-sub"><code>${escapeHtml(h.artifact_file)}</code></div>
              <div class="card-sub">
                Version: <code>${escapeHtml(h.model_version)}</code> · ${escapeHtml(h.feature_count)} features · &gt;=${escapeHtml(h.threshold)} cases · Train: ${escapeHtml(h.training_period)}
              </div>
              <div style="font-size:0.8rem;line-height:1.45;">
                <strong>2024 Holdout Brier / ECE:</strong><br/>
                Raw RF <code>${raw.brier_score} / ${raw.ece}</code> ·
                Sigmoid <code>${sig.brier_score} / ${sig.ece}</code> ·
                Isotonic <code>${iso.brier_score} / ${iso.ece}</code>
              </div>
              <div class="card-sub">${escapeHtml(limNote)}</div>
            </div>
          `;
        });
        listEl.innerHTML = cards.join("");
      }
    } catch (err) {
      if (listEl) {
        listEl.innerHTML = `
          <div class="emergency-box">
            <strong>Failed to load calibration artifacts:</strong> ${escapeHtml(err.message)}
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderMlPage()">Retry Calibration</button>
            </div>
          </div>
        `;
      }
    }
  }

  async function handleAdminLogin(e) {
    e.preventDefault();
    const statusEl = document.getElementById("admin-auth-status");
    const username = document.getElementById("admin-username")?.value?.trim() || "";
    const password = document.getElementById("admin-password")?.value || "";
    if (!statusEl) return;

    statusEl.textContent = "Authenticating...";
    try {
      const res = await fetch("/api/admin/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        adminToken = null;
        statusEl.textContent = `Authentication failed: ${data.error || "Invalid credentials"}`;
        window.DengueGuardApp.showToast("Admin authentication failed", "error");
        return;
      }
      adminToken = data.token;
      document.getElementById("admin-password").value = "";
      statusEl.textContent = `Authenticated as ${username} (token expires in ${Math.round((data.expires_in_seconds || 7200) / 60)} min)`;
      window.DengueGuardApp.showToast("Admin session authenticated");
      filterReports();
    } catch (err) {
      adminToken = null;
      statusEl.textContent = `Login error: ${err.message}`;
    }
  }

  async function handleAdminUpload(e) {
    e.preventDefault();
    const statusEl = document.getElementById("admin-upload-status");
    const sourceInput = document.getElementById("admin-csv-source");
    const fileInput = document.getElementById("admin-csv-file");
    if (!statusEl) return;

    if (!adminToken) {
      statusEl.textContent = "Blocked: Authenticate an administrator session first.";
      window.DengueGuardApp.showToast("Admin login required before CSV upload", "error");
      return;
    }
    const file = fileInput?.files?.[0];
    if (!file) {
      statusEl.textContent = "Please choose a weekly CSV file.";
      return;
    }

    const formData = new FormData();
    formData.append("source", sourceInput?.value?.trim() || "");
    formData.append("file", file);

    statusEl.textContent = "Validating CSV schema, divisions, duplicates, and week continuity...";
    try {
      const res = await fetch("/api/admin/upload-weekly-csv", {
        method: "POST",
        headers: { Authorization: `Bearer ${adminToken}` },
        body: formData,
      });
      const data = await res.json();
      if (!res.ok) {
        statusEl.textContent = `Rejected (${res.status}): ${data.error || "Validation error"}`;
        window.DengueGuardApp.showToast("CSV upload rejected by validation rules", "error");
        return;
      }
      const up = data.upload || {};
      statusEl.textContent = `Accepted ${up.row_count} rows (batch ${up.upload_code || "saved"}, raw file preserved: ${up.original_filename || "archived"}). Re-checking live forecast gates...`;
      window.DengueGuardApp.showToast("Weekly surveillance CSV validated and saved");
      checkLiveForecast();
    } catch (err) {
      statusEl.textContent = `Upload failed: ${err.message}`;
    }
  }

  async function renderMlPage() {
    populateSelectors();
    checkLiveForecast();
    renderCalibrationSection();
    const geoStatusPre = document.getElementById("ml-geo-limitations");
    const tbodyPre = document.getElementById("ml-metrics-body");
    if (!cachedMlReport && geoStatusPre) {
      geoStatusPre.innerHTML = `<div class="factor-row">${skeletonLinesHtml(2)}</div>`;
    }
    if (!cachedMlReport && tbodyPre) {
      tbodyPre.innerHTML = `<tr><td colspan="7">${skeletonLinesHtml(3)}</td></tr>`;
    }
    try {
      if (!cachedMlReport) {
        const res = await fetch("/api/ml-status");
        if (!res.ok) throw new Error("Could not load ML assessment report.");
        cachedMlReport = await res.json();
      }
      if (!cachedEwReport) {
        const ewRes = await fetch("/api/early-warning-research");
        if (ewRes.ok) cachedEwReport = await ewRes.json();
      }

      const report = cachedMlReport;
      const ew = cachedEwReport;
      const distInfo = report.district_level_ml || {};
      const divOfficial = report.division_official_2026_only_status || {};
      const divExp = report.division_weekly_experiment || {};
      const natExp = report.national_weekly_experiment || {};

      const geoStatusEl = document.getElementById("ml-geo-limitations");
      const summaryEl = document.getElementById("ml-national-summary");
      const kpiRow = document.getElementById("ml-kpi-row");
      const tbody = document.getElementById("ml-metrics-body");
      const limEl = document.getElementById("ml-limitations-list");

      if (selectedMlScope.startsWith("ew_") && ew && ew.horizons) {
        const hKey = selectedMlScope === "ew_2w" ? "2w_ahead" : selectedMlScope === "ew_3w" ? "3w_ahead" : "4w_ahead";
        const hData = ew.horizons[hKey];
        const rfM = hData.models.E_combined_random_forest;
        const persistM = hData.models.A_persistence_baseline;
        const clim = hData.climate_contribution_evidence;

        if (geoStatusEl) {
          geoStatusEl.innerHTML = `
            <div class="factor-row" style="border-left:3px solid var(--critical);">
              <strong>Live 2026 Future Risk Alerts: Disabled</strong><br/>
              <span class="card-sub">${escapeHtml(ew.live_deployment_status?.reason || "")}</span>
            </div>
            <div class="factor-row" style="border-left:3px solid var(--teal);">
              <strong>Model Version: ${escapeHtml(ew.model_version)} · Horizon: ${hData.horizon_weeks}-Week-Ahead · Last Panel Date: ${escapeHtml(ew.last_observation_date_in_panel)}</strong><br/>
              <span class="card-sub">Coverage: ${escapeHtml(ew.geographic_coverage)} · Train: ${escapeHtml(ew.training_period)} · Test: ${escapeHtml(ew.test_period)}</span>
            </div>
          `;
        }

        if (kpiRow) {
          kpiRow.innerHTML = `
            <div class="kpi-card">
              <div class="kpi-top"><span>Combined RF PR-AUC</span><span class="demo-chip chip-teal">${hData.horizon_weeks}w Ahead</span></div>
              <div class="kpi-val">${rfM.pr_auc.toFixed(3)}</div>
              <div class="kpi-foot">Δ vs Dengue-Only RF: +${clim.rf_delta_pr_auc_combined_vs_dengue_only.toFixed(3)}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-top"><span>Balanced Accuracy</span><span class="demo-chip chip-info">Out-of-Time</span></div>
              <div class="kpi-val">${(rfM.balanced_accuracy * 100).toFixed(1)}%</div>
              <div class="kpi-foot">Persistence: ${(persistM.balanced_accuracy * 100).toFixed(1)}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-top"><span>Weather Perm. Share</span><span class="demo-chip chip-teal">Explainable AI</span></div>
              <div class="kpi-val">${clim.permutation_weather_share_pct}%</div>
              <div class="kpi-foot">Historical Cases: ${clim.permutation_historical_dengue_share_pct}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-top"><span>2024 Test Pos. Rate</span><span class="demo-chip">Imbalanced</span></div>
              <div class="kpi-val">${(hData.class_imbalance.test_positive_rate * 100).toFixed(1)}%</div>
              <div class="kpi-foot">${hData.train_rows} train / ${hData.test_rows} test rows</div>
            </div>
          `;
        }

        if (summaryEl) {
          summaryEl.textContent = `${hData.target_definition} · Offline Benchmark Only (Not Live 2026 Prediction)`;
        }

        const ewNames = {
          A_persistence_baseline: "A. Persistence Baseline",
          B_dengue_only_logreg: "B. Historical Dengue-Only (LogReg)",
          C_weather_only_logreg: "C. Weather-Only (LogReg)",
          D_combined_logreg: "D. Combined Weather + Dengue (LogReg)",
          E_combined_random_forest: "E. Combined Weather + Dengue (Random Forest)",
        };

        if (tbody) {
          tbody.innerHTML = Object.entries(hData.models)
            .map(
              ([k, m]) => `
              <tr>
                <td><strong>${escapeHtml(ewNames[k] || k)}</strong></td>
                <td>${(m.accuracy * 100).toFixed(1)}%</td>
                <td>${(m.macro_f1 * 100).toFixed(1)}%</td>
                <td>${(m.balanced_accuracy * 100).toFixed(1)}% / <strong>${m.pr_auc.toFixed(3)}</strong></td>
                <td>${(m.precision * 100).toFixed(1)}%</td>
                <td>${(m.recall * 100).toFixed(1)}%</td>
                <td><code>${JSON.stringify(m.confusion_matrix)}</code></td>
              </tr>
            `
            )
            .join("");
        }

        if (limEl) {
          const allNotes = [
            hData.explainability.causation_disclaimer,
            ...(ew.limitations || []),
          ];
          limEl.innerHTML = allNotes
            .map((l) => `<div class="factor-row">${escapeHtml(l)}</div>`)
            .join("");
        }

        const subEl = document.getElementById("ml-explain-subtitle");
        if (subEl) {
          subEl.textContent = "Permutation importance on 2024 holdout (PR-AUC drop) · Blue = Historical Cases, Teal = Weather";
        }

        window.DengueGuardCharts.renderMlFeatureImportances(
          null,
          hData.explainability.rf_permutation_importance_pr_auc
        );
        return;
      }

      const activeExp = selectedMlScope === "national" ? natExp : (divExp.supported ? divExp : natExp);

      if (geoStatusEl) {
        geoStatusEl.innerHTML = `
          <div class="factor-row" style="border-left:3px solid var(--critical);">
            <strong>District-Level (ADM2) Predictions: Disabled (0 rows)</strong><br/>
            <span class="card-sub">${escapeHtml(distInfo.reason || "")}</span>
          </div>
          <div class="factor-row" style="border-left:3px solid var(--moderate);">
            <strong>Live 2026 Division Forecasting: Disabled (${divOfficial.available_rows || 0} official 2026 rows)</strong><br/>
            <span class="card-sub">${escapeHtml(divOfficial.reason || "")}</span>
          </div>
        `;
      }

      if (!activeExp.supported) {
        if (summaryEl) {
          summaryEl.innerHTML = `<span class="emergency-box">Chronological ML Benchmark Unavailable: ${escapeHtml(activeExp.status || activeExp.reason || "Missing aligned weather dataset.")}</span>`;
        }
        return;
      }

      const rfM = activeExp.models?.random_forest || {};
      const persistM = activeExp.models?.persistence_lag1_baseline || {};
      const lrM = activeExp.models?.logistic_regression || {};

      if (kpiRow) {
        kpiRow.innerHTML = `
          <div class="kpi-card">
            <div class="kpi-top"><span>Random Forest Accuracy</span><span class="demo-chip chip-info">Out-of-Time</span></div>
            <div class="kpi-val">${(rfM.accuracy * 100).toFixed(1)}%</div>
            <div class="kpi-foot">Macro-F1: ${(rfM.macro_f1 * 100).toFixed(1)}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span>Persistence Baseline</span><span class="demo-chip">Prior Week</span></div>
            <div class="kpi-val">${(persistM.accuracy * 100).toFixed(1)}%</div>
            <div class="kpi-foot">Macro-F1: ${(persistM.macro_f1 * 100).toFixed(1)}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span>Logistic Regression</span><span class="demo-chip">Scaled Linear</span></div>
            <div class="kpi-val">${(lrM.accuracy * 100).toFixed(1)}%</div>
            <div class="kpi-foot">Macro-F1: ${(lrM.macro_f1 * 100).toFixed(1)}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-top"><span>Chronological Split</span><span class="demo-chip chip-teal">Zero Leakage</span></div>
            <div class="kpi-val">${activeExp.train_rows} / ${activeExp.test_rows}</div>
            <div class="kpi-foot">Train / Test observations</div>
          </div>
        `;
      }

      if (summaryEl) {
        summaryEl.textContent = `${activeExp.scope} · ${activeExp.target_definition} · ${activeExp.split_strategy}`;
      }

      const modelNames = {
        most_frequent_baseline: "Baseline: Most Frequent Class",
        persistence_lag1_baseline: "Baseline: Persistence (Prior Week)",
        logistic_regression: "Logistic Regression (Scaled)",
        random_forest: "Random Forest Classifier",
      };

      if (tbody && activeExp.models) {
        tbody.innerHTML = Object.entries(activeExp.models)
          .map(
            ([key, m]) => `
            <tr>
              <td><strong>${escapeHtml(modelNames[key] || key)}</strong></td>
              <td>${(m.accuracy * 100).toFixed(1)}%</td>
              <td>${(m.macro_f1 * 100).toFixed(1)}%</td>
              <td>—</td>
              <td>${(m.precision_elevated * 100).toFixed(1)}%</td>
              <td>${(m.recall_elevated * 100).toFixed(1)}%</td>
              <td><code>${JSON.stringify(m.confusion_matrix)}</code></td>
            </tr>
          `
          )
          .join("");
      }

      if (limEl && Array.isArray(activeExp.limitations)) {
        limEl.innerHTML = activeExp.limitations
          .map((l) => `<div class="factor-row">${escapeHtml(l)}</div>`)
          .join("");
      }

      const subEl = document.getElementById("ml-explain-subtitle");
      if (subEl) {
        subEl.textContent = "Random Forest Gini importance across lagged cases & NASA POWER weather";
      }

      window.DengueGuardCharts.renderMlFeatureImportances(activeExp.random_forest_feature_importances);
    } catch (err) {
      const geoStatusEl = document.getElementById("ml-geo-limitations");
      if (geoStatusEl) {
        geoStatusEl.innerHTML = `
          <div class="emergency-box">
            <strong>Failed to load ML status:</strong> ${escapeHtml(err.message)}
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderMlPage()">Retry ML Audit</button>
            </div>
          </div>
        `;
      }
    }
  }

  // ---------------- Citizen Reporting (Persisted Surveillance DB) ----------------
  function filterReports() {
    const container = document.getElementById("citizen-reports-list");
    const badgeEl = document.getElementById("reports-count-badge");
    if (!container) return;

    const searchQ = (document.getElementById("reports-search-input")?.value || "").trim().toLowerCase();
    const statusFilter = document.getElementById("reports-status-filter")?.value || "All";

    if (cachedReports.length === 0) {
      if (badgeEl) badgeEl.textContent = "0 Reports";
      container.innerHTML = `
        <div class="empty-state-box">
          <strong>No community breeding-site reports submitted yet</strong>
          <span class="card-sub">Submit a hazard report using the reporting form to persist it in the surveillance database.</span>
          <div class="state-actions">
            <button type="button" class="btn btn-blue btn-sm" onclick="window.DengueGuardDashboard.focusReportForm()">Open Reporting Form</button>
          </div>
        </div>
      `;
      return;
    }

    const filtered = cachedReports.filter((r) => {
      const matchStatus = statusFilter === "All" || r.status === statusFilter;
      const haystack = `${r.report_code} ${r.division} ${r.category} ${r.address} ${r.description}`.toLowerCase();
      const matchSearch = !searchQ || haystack.includes(searchQ);
      return matchStatus && matchSearch;
    });

    if (badgeEl) {
      badgeEl.textContent =
        filtered.length === cachedReports.length
          ? `${cachedReports.length} Reports`
          : `${filtered.length} of ${cachedReports.length} Reports`;
    }

    if (filtered.length === 0) {
      container.innerHTML = `
        <div class="empty-state-box">
          <strong>No submitted reports match your filters</strong>
          <span class="card-sub">Try clearing the search term or resetting status filters.</span>
          <div class="state-actions">
            <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.resetReportFilters()">Reset Report Filters</button>
          </div>
        </div>
      `;
      return;
    }

    container.innerHTML = filtered
      .map(
        (r) => `
        <article class="report-card">
          <div class="report-card-head">
            <div class="report-card-title">
              <strong>${escapeHtml(r.report_code)} · ${escapeHtml(r.division)}</strong>
              <span class="demo-chip">${escapeHtml(r.category)}</span>
            </div>
            <span class="demo-chip chip-info">${escapeHtml(r.status)}</span>
          </div>
          <div class="report-card-address"><strong>Location:</strong> ${escapeHtml(r.address)}</div>
          <p class="report-card-desc">${escapeHtml(r.description)}</p>
          ${r.photo_data && isSafeRasterDataUrl(r.photo_data) ? `<img src="${escapeHtml(r.photo_data)}" alt="Breeding site evidence" class="photo-preview" />` : ""}
          <div class="report-card-foot">
            <span class="card-sub">
              By ${escapeHtml(r.reporter_name)} · ${escapeHtml(r.created_at)}
            </span>
            ${
              adminToken
                ? `<select class="btn btn-ghost btn-sm" aria-label="Update report status" onchange="window.DengueGuardDashboard.updateReportStatus(${Number(r.id)}, this.value)">
                    ${cachedReportStatuses
                      .map(
                        (st) =>
                          `<option value="${escapeHtml(st)}" ${st === r.status ? "selected" : ""}>${escapeHtml(st)}</option>`
                      )
                      .join("")}
                  </select>`
                : `<span class="card-sub">Moderation: Admin sign-in required</span>`
            }
          </div>
        </article>
      `
      )
      .join("");
  }

  function resetReportFilters() {
    const searchEl = document.getElementById("reports-search-input");
    const statusEl = document.getElementById("reports-status-filter");
    if (searchEl) searchEl.value = "";
    if (statusEl) statusEl.value = "All";
    filterReports();
  }

  async function renderReportsPage() {
    populateSelectors();
    const container = document.getElementById("citizen-reports-list");
    const badgeEl = document.getElementById("reports-count-badge");
    const statusSel = document.getElementById("reports-status-filter");
    if (!container) return;
    container.innerHTML = `<div class="factor-row">${skeletonLinesHtml(3)}</div>`;

    try {
      const res = await fetch("/api/reports");
      if (!res.ok) throw new Error("Could not load citizen reports from surveillance database.");
      const data = await res.json();
      cachedReports = data.reports || [];
      cachedReportStatuses = data.valid_statuses || [];

      if (statusSel) {
        const prev = statusSel.value || "All";
        statusSel.innerHTML = [
          `<option value="All">All Statuses</option>`,
          ...cachedReportStatuses.map(
            (st) => `<option value="${escapeHtml(st)}">${escapeHtml(st)}</option>`
          ),
        ].join("");
        if (prev === "All" || cachedReportStatuses.includes(prev)) {
          statusSel.value = prev;
        }
      }

      filterReports();
    } catch (err) {
      cachedReports = [];
      if (badgeEl) badgeEl.textContent = "Feed Unavailable";
      container.innerHTML = `
        <div class="emergency-box">
          <strong>Unable to load reports:</strong> ${escapeHtml(err.message)}
          <div class="state-actions">
            <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderReportsPage()">Retry Reports</button>
          </div>
        </div>
      `;
    }
  }

  async function handleReportSubmit(e, uploadedPhotoDataUrl) {
    e.preventDefault();
    const errBox = document.getElementById("report-error-box");
    const okBox = document.getElementById("report-success-box");
    const submitBtn = e.target.querySelector('button[type="submit"]');
    errBox?.classList.add("hidden");
    okBox?.classList.add("hidden");

    const payload = {
      reporter_name: document.getElementById("report-name").value.trim(),
      division: document.getElementById("report-district").value,
      address: document.getElementById("report-address").value.trim(),
      category: document.getElementById("report-category").value,
      description: document.getElementById("report-desc").value.trim(),
      photo_data: uploadedPhotoDataUrl || "",
    };

    if (submitBtn) submitBtn.disabled = true;
    try {
      const res = await fetch("/api/reports", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        if (errBox) {
          errBox.textContent = data.error || "Could not save report.";
          errBox.classList.remove("hidden");
        }
        return false;
      }

      if (okBox) {
        okBox.textContent = `Saved ${data.report.report_code} to surveillance database (${data.report.status}).`;
        okBox.classList.remove("hidden");
      }
      window.DengueGuardApp.showToast(`Report ${data.report.report_code} saved`);
      e.target.reset();
      const addrCount = document.getElementById("report-address-count");
      const descCount = document.getElementById("report-desc-count");
      if (addrCount) addrCount.textContent = "0 / 180";
      if (descCount) descCount.textContent = "0 / 600";
      document.getElementById("report-photo-preview")?.classList.add("hidden");
      document.getElementById("report-photo-meta")?.classList.add("hidden");

      await renderReportsPage();
      await renderOverview();
      await renderAlertsPage();
      return true;
    } catch (err) {
      if (errBox) {
        errBox.textContent = `Network error submitting report: ${err.message}`;
        errBox.classList.remove("hidden");
      }
      return false;
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function updateReportStatus(reportId, status) {
    if (!adminToken) {
      window.DengueGuardApp.showToast("Administrator sign-in on AI Risk Analysis is required to moderate status.");
      return;
    }
    try {
      const res = await fetch(`/api/reports/${Number(reportId)}/status`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${adminToken}`,
        },
        body: JSON.stringify({ status }),
      });
      if (res.status === 401 || res.status === 403) {
        adminToken = null;
        window.DengueGuardApp.showToast("Admin session expired. Sign in again to moderate reports.");
        await renderReportsPage();
        return;
      }
      if (res.ok) {
        window.DengueGuardApp.showToast(`Updated report status to "${status}"`);
        await renderReportsPage();
        await renderAlertsPage();
      }
    } catch (err) {
      console.error("Failed to update report status:", err);
    }
  }

  // ---------------- Prevention & Checklist ----------------
  function renderPreventionPage() {
    const checked = getCheckedIds();
    const listEl = document.getElementById("prevention-checklist-list");
    if (!listEl) return;

    listEl.innerHTML = PREVENTION_CHECKLIST.map((item) => {
      const isChecked = checked.includes(item.id);
      return `
        <label class="checklist-item ${isChecked ? "checked" : ""}">
          <input type="checkbox" ${isChecked ? "checked" : ""} onchange="window.DengueGuardDashboard.toggleChecklist('${item.id}')" />
          <div style="flex:1;min-width:0;">
            <strong style="font-size:0.88rem;display:block;">${escapeHtml(item.title)}</strong>
            <span class="card-sub">Recommended: ${escapeHtml(item.frequency)}</span>
          </div>
          <span class="demo-chip ${isChecked ? "chip-teal" : ""}">${isChecked ? "Done" : escapeHtml(item.frequency)}</span>
        </label>
      `;
    }).join("");

    const pct = Math.round((checked.length / PREVENTION_CHECKLIST.length) * 100);
    document.getElementById("checklist-progress-text").textContent =
      `${checked.length} of ${PREVENTION_CHECKLIST.length} completed (${pct}%)`;
    document.getElementById("checklist-progress-bar").style.width = `${pct}%`;
  }

  function toggleChecklist(id) {
    let checked = getCheckedIds();
    if (checked.includes(id)) checked = checked.filter((x) => x !== id);
    else checked.push(id);
    localStorage.setItem(CHECKLIST_KEY, JSON.stringify(checked));
    renderPreventionPage();
  }

  function resetChecklist() {
    localStorage.setItem(CHECKLIST_KEY, JSON.stringify([]));
    renderPreventionPage();
  }

  // ---------------- Advisories & Alerts ----------------
  async function renderAlertsPage(filterType) {
    if (filterType) activeAlertFilter = filterType;
    const listElPre = document.getElementById("alerts-list-container");
    if (listElPre && cachedAdvisories.length === 0) {
      listElPre.innerHTML = `<div class="factor-row">${skeletonLinesHtml(3)}</div>`;
    }

    lastAlertsFetchFailed = false;
    try {
      const res = await fetch("/api/alerts");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      cachedAdvisories = data.advisories || [];
    } catch {
      lastAlertsFetchFailed = true;
      cachedAdvisories = [];
    }

    const count = cachedAdvisories.length;
    const topBadge = document.getElementById("topbar-notif-count");
    const sideBadge = document.getElementById("sidebar-alert-badge");
    if (topBadge) {
      topBadge.textContent = count;
      topBadge.classList.toggle("hidden", count === 0);
    }
    if (sideBadge) {
      sideBadge.textContent = count;
      sideBadge.classList.toggle("hidden", count === 0);
    }

    const filtered = cachedAdvisories.filter(
      (a) => activeAlertFilter === "All" || a.type === activeAlertFilter
    );

    const summaryCountEl = document.getElementById("alerts-summary-count");
    if (summaryCountEl) {
      if (lastAlertsFetchFailed) {
        summaryCountEl.textContent = "Feed Unavailable";
      } else if (activeAlertFilter === "All") {
        summaryCountEl.textContent = `${count} Advisories`;
      } else {
        summaryCountEl.textContent = `${filtered.length} of ${count} Advisories`;
      }
    }

    const listEl = document.getElementById("alerts-list-container");
    if (listEl) {
      if (lastAlertsFetchFailed) {
        listEl.innerHTML = `
          <div class="emergency-box">
            <strong>Unable to load advisories right now.</strong>
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderAlertsPage()">Retry Advisories</button>
            </div>
          </div>
        `;
      } else if (filtered.length === 0) {
        listEl.innerHTML = `
          <div class="empty-state-box">
            <strong>No advisories match this filter</strong>
            <span class="card-sub">Switch back to all advisories to inspect observed surveillance and community entries.</span>
            <div class="state-actions">
              <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardDashboard.renderAlertsPage('All')">Show All Advisories</button>
            </div>
          </div>
        `;
      } else {
        listEl.innerHTML = filtered
          .map((a) => {
            const sevClass = "sev-" + String(a.severity).toLowerCase().replace(/\s+/g, "-");
            const sourceLabel =
              a.source_type === "official_surveillance"
                ? "Official Surveillance Snapshot"
                : "Community Report (Persisted)";
            return `
              <article class="alert-card ${sevClass}">
                <div class="advisory-head">
                  <div class="advisory-badges">
                    <span class="risk-pill ${badgeClass(a.severity)}">${escapeHtml(a.severity)}</span>
                    <span class="demo-chip chip-info">${escapeHtml(sourceLabel)} · ${escapeHtml(a.division)}</span>
                    <span class="demo-chip">${escapeHtml(a.assessment_kind || "Observed Burden")}</span>
                  </div>
                  <span class="card-sub">${escapeHtml(a.timestamp)}</span>
                </div>
                <h3 class="advisory-title">${escapeHtml(a.title)}</h3>
                <p class="advisory-message">${escapeHtml(a.message)}</p>
                <div class="advisory-action-callout">
                  <strong>Recommended Action:</strong> ${escapeHtml(a.action)}
                </div>
                <div class="advisory-meta-strip">
                  <span><strong>Source:</strong> ${escapeHtml(a.data_source || "Unavailable")}</span>
                  <span><strong>Period:</strong> ${escapeHtml(a.observation_period || "Unavailable")}</span>
                  <span><strong>Coverage:</strong> ${escapeHtml(a.geographic_coverage || "Unavailable")}</span>
                  <span><strong>Updated:</strong> ${escapeHtml(a.last_updated || "Unavailable")}</span>
                </div>
                <details class="advisory-provenance">
                  <summary>Methodology &amp; Provenance</summary>
                  <div class="advisory-provenance-grid">
                    <div class="factor-row"><strong>Data Source:</strong> ${escapeHtml(a.data_source || "Unavailable")}</div>
                    <div class="factor-row"><strong>Observation Period:</strong> ${escapeHtml(a.observation_period || "Unavailable")}</div>
                    <div class="factor-row"><strong>Geographic Coverage:</strong> ${escapeHtml(a.geographic_coverage || "Unavailable")}</div>
                    <div class="factor-row"><strong>Last Updated:</strong> ${escapeHtml(a.last_updated || "Unavailable")}</div>
                  </div>
                  <div class="factor-row" style="margin-top:8px;">
                    <strong>Assessment Methodology:</strong> ${escapeHtml(a.risk_methodology || "Rule-based summary")}
                  </div>
                </details>
              </article>
            `;
          })
          .join("");
      }
    }

    const popList = document.getElementById("topbar-notif-list");
    if (popList) {
      if (cachedAdvisories.length === 0) {
        popList.innerHTML = `<div class="card-sub" style="padding:10px 0;">No active advisories.</div>`;
      } else {
        popList.innerHTML = cachedAdvisories
          .slice(0, 4)
          .map(
            (a) => `
            <div style="padding:8px 0;border-bottom:1px solid var(--border);font-size:0.8rem;">
              <strong>${escapeHtml(a.division)}:</strong> ${escapeHtml(a.title)}
              <div class="card-sub">${escapeHtml(a.timestamp)}</div>
            </div>
          `
          )
          .join("");
      }
    }
  }

  return {
    DIVISIONS_LIST,
    renderOverview,
    renderWeatherPage,
    setMlScope,
    renderMlPage,
    checkLiveForecast,
    handleAdminLogin,
    handleAdminUpload,
    renderReportsPage,
    filterReports,
    resetReportFilters,
    handleReportSubmit,
    updateReportStatus,
    renderPreventionPage,
    toggleChecklist,
    resetChecklist,
    renderAlertsPage,
    focusReportForm,
  };
})();
