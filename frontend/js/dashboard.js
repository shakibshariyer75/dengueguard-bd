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
  let activeAlertFilter = "All";
  let cachedAdvisories = [];

  function badgeClass(level) {
    return "risk-" + String(level || "low").toLowerCase().replace(/\s+/g, "-");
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
    try {
      const [dashRes, reportsRes, weatherRes] = await Promise.all([
        fetch("/api/dashboard"),
        fetch("/api/reports"),
        fetch("/api/weather?division=dhaka&days=14"),
      ]);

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
      const weatherStrip = document.getElementById("overview-weather-strip");
      if (weatherStrip) {
        if (weatherRes.ok) {
          const w = await weatherRes.json();
          if (w.available && w.summary) {
            weatherStrip.innerHTML = `
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div>
                  <strong>Dhaka Weather (${escapeHtml(w.summary.latest_date)})</strong>
                  <div class="card-sub">${escapeHtml(w.source)}</div>
                </div>
                <div class="tabular-nums" style="display:flex;gap:12px;font-size:0.84rem;">
                  <span><strong>${w.summary.latest_temp_c.toFixed(1)}°C</strong></span>
                  <span><strong>${w.summary.latest_humidity_pct.toFixed(0)}%</strong> RH</span>
                  <span><strong>${w.summary.total_14d_rain_mm.toFixed(1)} mm</strong> (14d)</span>
                </div>
              </div>
            `;
          } else {
            weatherStrip.innerHTML = `<span class="card-sub">NASA POWER weather unavailable: ${escapeHtml(w.error || "No data")}</span>`;
          }
        } else {
          weatherStrip.innerHTML = `<span class="card-sub">NASA POWER weather temporarily unavailable.</span>`;
        }
      }

      // Recent community reports preview in Overview
      const recentReportsEl = document.getElementById("overview-recent-reports");
      if (recentReportsEl && reportsRes.ok) {
        const repData = await reportsRes.json();
        const reps = repData.reports || [];
        if (reps.length === 0) {
          recentReportsEl.innerHTML = `
            <div class="activity-item">
              <span class="icon-box icon-teal" style="width:30px;height:30px;margin:0;flex-shrink:0;"><i data-lucide="inbox" style="width:15px;height:15px;"></i></span>
              <div>
                <strong>No citizen reports submitted yet</strong>
                <div class="card-sub">Submissions from the Citizen Reports page appear here from SQLite.</div>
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
      }

      // Division-wise Ranking Table
      const tbody = document.getElementById("district-ranking-body");
      if (tbody) {
        tbody.innerHTML = divisions
          .map(
            (d, idx) => `
            <tr onclick="window.DengueGuardApp.openMapForDistrict('${d.division_id}')">
              <td><strong>#${idx + 1}</strong></td>
              <td><strong>${escapeHtml(d.division)} Division</strong><br/><span class="card-sub">Pop: ${Number(d.population).toLocaleString()}</span></td>
              <td><strong>${Number(d.dengue_cases_cumulative).toLocaleString()}</strong> cases · ${d.dengue_deaths_cumulative} deaths</td>
              <td><strong>${d.incidence_per_100k}</strong> / 100k</td>
              <td><span class="risk-pill ${badgeClass(d.observed_burden_tier)}">${escapeHtml(d.observed_burden_tier)}</span></td>
            </tr>
          `
          )
          .join("");
      }

      // Dataset Provenance & Audit List
      const actEl = document.getElementById("recent-activity-list");
      if (actEl) {
        actEl.innerHTML = metadata
          .map(
            (m) => `
            <div class="activity-item">
              <span class="icon-box icon-info" style="width:30px;height:30px;margin:0;flex-shrink:0;">
                <i data-lucide="database" style="width:15px;height:15px;"></i>
              </span>
              <div>
                <div><strong>${escapeHtml(m.dataset_key)}</strong> · ${escapeHtml(m.date_range)}</div>
                <span class="card-sub">${m.record_count} rows · Missing: ${m.missing_count}, Duplicates: ${m.duplicate_count}</span>
                <div class="card-sub">${escapeHtml(m.notes)}</div>
              </div>
            </div>
          `
          )
          .join("");
      }

      window.DengueGuardCharts.renderDashboardCharts(data);
      if (window.lucide) window.lucide.createIcons();
    } catch (err) {
      document.getElementById("dashboard-last-updated").textContent = `Data unavailable: ${err.message}`;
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

    labelEl.textContent = "Fetching NASA POWER daily weather observations...";
    [tempEl, humEl, rainEl].forEach((el) => el?.classList.add("skeleton"));

    try {
      const url = `/api/weather?division=${encodeURIComponent(selectedWeatherDivisionId)}&days=30${forceRefresh ? "&refresh=1" : ""}`;
      const res = await fetch(url);
      const data = await res.json();

      [tempEl, humEl, rainEl].forEach((el) => el?.classList.remove("skeleton"));

      if (!res.ok || !data.available) {
        tempEl.textContent = "Unavailable";
        humEl.textContent = "Unavailable";
        rainEl.textContent = "Unavailable";
        labelEl.textContent = data.error || "NASA POWER weather data is currently unavailable.";
        if (statusBox) {
          statusBox.className = "emergency-box";
          statusBox.classList.remove("hidden");
          statusBox.innerHTML = `<strong>Weather Data Unavailable:</strong> ${escapeHtml(data.error || "Upstream API unreachable.")}`;
        }
        window.DengueGuardCharts.renderWeatherCharts(null);
        return;
      }

      if (statusBox) statusBox.classList.add("hidden");
      const sum = data.summary;
      tempEl.textContent = `${sum.latest_temp_c.toFixed(1)} °C`;
      humEl.textContent = `${sum.latest_humidity_pct.toFixed(1)}%`;
      rainEl.textContent = `${sum.total_14d_rain_mm.toFixed(1)} mm`;
      labelEl.textContent =
        `${data.division.name} Division · ${data.source} (${data.date_range})${data.from_cache ? " · SQLite Cached" : " · Live Fetch"}`;

      window.DengueGuardCharts.renderWeatherCharts(data);
      if (forceRefresh) {
        window.DengueGuardApp.showToast(`Refreshed NASA POWER weather for ${data.division.name}`);
      }
    } catch (err) {
      [tempEl, humEl, rainEl].forEach((el) => el?.classList.remove("skeleton"));
      labelEl.textContent = `Weather request failed: ${err.message}`;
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
    box.innerHTML = `<div class="factor-row">Checking 6 safety gates for ${escapeHtml(divId)} (${horizon}w)...</div>`;

    try {
      const res = await fetch(
        `/api/forecast?division=${encodeURIComponent(divId)}&horizon=${encodeURIComponent(horizon)}`
      );
      const data = await res.json();
      const gates = data.gates || {};
      const gateLabels = {
        model_supported: "1. Horizon Artifact",
        calibration_acceptable: "2. Calibration OK",
        current_data_available: "3. Current Weekly CSV (>=4 wks)",
        observation_recent: "4. Observation Fresh (<=21d)",
        weather_features_available: "5. NASA POWER Weather Aligned",
        schema_valid: "6. Feature Schema Valid",
      };

      const gatePills = Object.entries(gateLabels)
        .map(([k, label]) => {
          const ok = Boolean(gates[k]);
          return `<span class="demo-chip ${ok ? "chip-teal" : "chip-critical"}" style="margin:2px;">${ok ? "PASS" : "BLOCKED"}: ${escapeHtml(label)}</span>`;
        })
        .join(" ");

      if (!data.forecast_available) {
        const reasonsHtml = (data.reasons || [])
          .map((r) => `<li>${escapeHtml(r)}</li>`)
          .join("");
        box.innerHTML = `
          <div class="factor-row" style="border-left:3px solid var(--critical);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
              <strong>Live Forecast Disabled — ${escapeHtml(data.division?.name || divId)} (${horizon}-Week Horizon)</strong>
              <span class="demo-chip chip-critical">Safety-Gated Unavailable State</span>
            </div>
            <div style="margin-bottom:8px;">${gatePills}</div>
            <ul style="margin:0 0 0 18px;font-size:0.82rem;color:var(--muted);">${reasonsHtml}</ul>
          </div>
        `;
      } else {
        const pct = (Number(data.predicted_outbreak_probability || 0) * 100).toFixed(1);
        const tier = data.predicted_risk_tier || "Low";
        const tierChip = tier === "High" ? "chip-critical" : tier === "Moderate" ? "chip-high" : "chip-teal";
        box.innerHTML = `
          <div class="factor-row" style="border-left:3px solid var(--teal);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
              <strong>${escapeHtml(data.division?.name || divId)} ${horizon}-Week Forward Outbreak Probability: ${pct}%</strong>
              <span class="demo-chip ${tierChip}">${escapeHtml(tier)} Risk · ${escapeHtml(data.prediction_kind || "Calibrated Forward Forecast")}</span>
            </div>
            <div style="margin-bottom:8px;">${gatePills}</div>
            <div class="card-sub">
              Last Validated Week: <strong>${escapeHtml(data.last_observation_week)}</strong> (${escapeHtml(data.last_observation_date)}) ·
              Weekly Threshold: &gt;=${escapeHtml(data.threshold_cases)} cases ·
              Method: ${escapeHtml(data.calibration_metadata?.method || "")} (2024 Holdout Brier: ${escapeHtml(data.calibration_metadata?.holdout_brier_score)})
            </div>
          </div>
        `;
      }
    } catch (err) {
      box.innerHTML = `<div class="emergency-box">Failed to check live forecast safety gates: ${escapeHtml(err.message)}</div>`;
    }
  }

  async function renderCalibrationSection() {
    const listEl = document.getElementById("calibration-artifacts-list");
    const subEl = document.getElementById("calibration-summary-sub");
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
            <div class="factor-row" style="border-left:3px solid ${activeHKey === hKey ? "var(--blue)" : "var(--teal)"};">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
                <strong>${escapeHtml(h.horizon_weeks)}-Week Model · <code>${escapeHtml(h.artifact_file)}</code></strong>
                <span class="demo-chip ${meta.calibration_acceptable ? "chip-teal" : "chip-critical"}">
                  ${meta.calibration_acceptable ? "Calibration Acceptable" : "Calibration Rejected"}
                </span>
              </div>
              <div class="card-sub" style="margin-bottom:4px;">
                Version: <code>${escapeHtml(h.model_version)}</code> · Features: ${escapeHtml(h.feature_count)} · Threshold: &gt;=${escapeHtml(h.threshold)} · Train: ${escapeHtml(h.training_period)}
              </div>
              <div style="font-size:0.81rem;margin-bottom:4px;">
                <strong>2024 Holdout Brier / ECE:</strong>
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
        listEl.innerHTML = `<div class="emergency-box">Failed to load calibration artifacts: ${escapeHtml(err.message)}</div>`;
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
        geoStatusEl.innerHTML = `<div class="emergency-box">Failed to load ML status: ${escapeHtml(err.message)}</div>`;
      }
    }
  }

  // ---------------- Citizen Reporting (SQLite) ----------------
  async function renderReportsPage() {
    populateSelectors();
    const container = document.getElementById("citizen-reports-list");
    if (!container) return;

    try {
      const res = await fetch("/api/reports");
      if (!res.ok) throw new Error("Could not load citizen reports from SQLite.");
      const data = await res.json();
      const reports = data.reports || [];
      const statuses = data.valid_statuses || [];

      if (reports.length === 0) {
        container.innerHTML = `
          <div class="factor-row">
            <strong>No community breeding-site reports submitted yet.</strong><br/>
            <span class="card-sub">Submit a hazard report on the left to persist it to <code>data/dengueguard.db</code>.</span>
          </div>
        `;
        return;
      }

      container.innerHTML = reports
        .map(
          (r) => `
          <div class="report-card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
              <strong>${escapeHtml(r.report_code)} · ${escapeHtml(r.division)} — ${escapeHtml(r.category)}</strong>
              <span class="demo-chip chip-info">${escapeHtml(r.status)}</span>
            </div>
            <div style="font-size:0.84rem;margin-bottom:4px;"><strong>Location:</strong> ${escapeHtml(r.address)}</div>
            <p style="font-size:0.84rem;color:var(--muted);margin-bottom:8px;">${escapeHtml(r.description)}</p>
            ${r.photo_data ? `<img src="${r.photo_data}" alt="Breeding site evidence" class="photo-preview" />` : ""}
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px;">
              <span style="font-size:0.75rem;color:var(--muted);">
                By ${escapeHtml(r.reporter_name)} · ${escapeHtml(r.created_at)}
              </span>
              <select class="btn btn-ghost btn-sm" aria-label="Update report status" onchange="window.DengueGuardDashboard.updateReportStatus(${r.id}, this.value)">
                ${statuses
                  .map(
                    (st) =>
                      `<option value="${escapeHtml(st)}" ${st === r.status ? "selected" : ""}>${escapeHtml(st)}</option>`
                  )
                  .join("")}
              </select>
            </div>
          </div>
        `
        )
        .join("");
    } catch (err) {
      container.innerHTML = `<div class="emergency-box">${escapeHtml(err.message)}</div>`;
    }
  }

  async function handleReportSubmit(e, uploadedPhotoDataUrl) {
    e.preventDefault();
    const errBox = document.getElementById("report-error-box");
    const okBox = document.getElementById("report-success-box");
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
        return;
      }

      if (okBox) {
        okBox.textContent = `Saved ${data.report.report_code} to SQLite database (${data.report.status}).`;
        okBox.classList.remove("hidden");
      }
      window.DengueGuardApp.showToast(`Report ${data.report.report_code} saved to SQLite`);
      e.target.reset();
      document.getElementById("report-photo-preview")?.classList.add("hidden");

      await renderReportsPage();
      await renderOverview();
      await renderAlertsPage();
    } catch (err) {
      if (errBox) {
        errBox.textContent = `Network error submitting report: ${err.message}`;
        errBox.classList.remove("hidden");
      }
    }
  }

  async function updateReportStatus(reportId, status) {
    try {
      const res = await fetch(`/api/reports/${reportId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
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
          <div style="flex:1;">
            <strong style="font-size:0.88rem;">${escapeHtml(item.title)}</strong>
            <div class="card-sub">Recommended: ${escapeHtml(item.frequency)}</div>
          </div>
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

  // ---------------- Advisories & Alerts ----------------
  async function renderAlertsPage(filterType) {
    if (filterType) activeAlertFilter = filterType;
    try {
      const res = await fetch("/api/alerts");
      if (!res.ok) throw new Error("Failed to load advisories.");
      const data = await res.json();
      cachedAdvisories = data.advisories || [];
    } catch {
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

    const listEl = document.getElementById("alerts-list-container");
    if (listEl) {
      if (filtered.length === 0) {
        listEl.innerHTML = `<div class="factor-row">No advisories match this filter.</div>`;
      } else {
        listEl.innerHTML = filtered
          .map((a) => {
            const sevClass = "sev-" + String(a.severity).toLowerCase().replace(/\s+/g, "-");
            const sourceLabel =
              a.source_type === "official_surveillance"
                ? "Official Surveillance Snapshot"
                : "Community Report (SQLite)";
            return `
              <div class="alert-card ${sevClass}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px;">
                  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                    <span class="risk-pill ${badgeClass(a.severity)}">${escapeHtml(a.severity)}</span>
                    <span class="demo-chip chip-info">${escapeHtml(sourceLabel)} · ${escapeHtml(a.division)}</span>
                    <span class="demo-chip">${escapeHtml(a.assessment_kind || "Observed Burden")}</span>
                  </div>
                  <span class="card-sub">${escapeHtml(a.timestamp)}</span>
                </div>
                <h3 style="font-size:1rem;font-weight:600;margin-bottom:5px;">${escapeHtml(a.title)}</h3>
                <p style="font-size:0.86rem;color:var(--muted);margin-bottom:12px;">${escapeHtml(a.message)}</p>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px;margin-bottom:10px;">
                  <div class="factor-row"><strong>Data Source:</strong> ${escapeHtml(a.data_source || "Unavailable")}</div>
                  <div class="factor-row"><strong>Observation Period:</strong> ${escapeHtml(a.observation_period || "Unavailable")}</div>
                  <div class="factor-row"><strong>Geographic Coverage:</strong> ${escapeHtml(a.geographic_coverage || "Unavailable")}</div>
                  <div class="factor-row"><strong>Last Updated:</strong> ${escapeHtml(a.last_updated || "Unavailable")}</div>
                </div>
                <div class="factor-row" style="margin-bottom:6px;">
                  <strong>Assessment Methodology:</strong> ${escapeHtml(a.risk_methodology || "Rule-based summary")}
                </div>
                <div class="factor-row" style="background:var(--teal-soft);border-color:#99F6E4;">
                  <strong>Recommended Action:</strong> ${escapeHtml(a.action)}
                </div>
              </div>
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
    handleReportSubmit,
    updateReportStatus,
    renderPreventionPage,
    toggleChecklist,
    renderAlertsPage,
  };
})();
