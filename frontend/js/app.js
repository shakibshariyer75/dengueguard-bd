/**
 * DengueGuard BD — Application Router, Breadcrumbs, Sidebar Collapse, Modals & Toasts
 */

window.DengueGuardApp = (() => {
  let currentPage = "landing";
  let uploadedPhotoDataUrl = "";
  const SIDEBAR_COLLAPSE_KEY = "dengueguard_sidebar_collapsed";

  const PAGE_TITLES = {
    landing: "Landing Home",
    overview: "Public Health Dashboard",
    map: "Bangladesh Risk Map",
    ai: "AI Risk Analysis & ML Audit",
    weather: "Weather Intelligence",
    reports: "Citizen Reports",
    prevention: "Prevention Center",
    alerts: "Early Warning & Advisories",
  };

  const PAGE_SHORT_TITLES = {
    landing: "Home",
    overview: "Overview",
    map: "Risk Map",
    ai: "AI Audit",
    weather: "Weather",
    reports: "Reports",
    prevention: "Prevention",
    alerts: "Advisories",
  };

  const ALLOWED_QUERY_PAGES = new Set([
    "overview",
    "map",
    "ai",
    "weather",
    "reports",
    "prevention",
    "alerts",
  ]);

  function getInitialPageFromQuery(search = window.location.search) {
    try {
      const params = new URLSearchParams(search || "");
      const candidate = (params.get("page") || "").trim().toLowerCase();
      return ALLOWED_QUERY_PAGES.has(candidate) ? candidate : "landing";
    } catch {
      return "landing";
    }
  }

  function showToast(message) {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3200);
  }

  function navigateTo(pageId) {
    if (!PAGE_TITLES[pageId]) pageId = "landing";
    currentPage = pageId;

    const landingView = document.getElementById("landing-view");
    const appShell = document.getElementById("app-shell");

    if (pageId === "landing") {
      landingView.classList.remove("hidden");
      appShell.classList.add("hidden");
      window.DengueGuardMap.initHeroMap();
      loadLandingSnapshot();
      setTimeout(() => window.DengueGuardMap.invalidateAll(), 120);
    } else {
      landingView.classList.add("hidden");
      appShell.classList.remove("hidden");

      const crumb = document.getElementById("breadcrumb-current");
      if (crumb) {
        const fullTitle = PAGE_TITLES[pageId];
        const shortTitle = PAGE_SHORT_TITLES[pageId] || fullTitle;
        crumb.innerHTML = `<span class="breadcrumb-full">${escapeHtml(fullTitle)}</span><span class="breadcrumb-short">${escapeHtml(shortTitle)}</span>`;
      }

      document.querySelectorAll(".workspace-page").forEach((sec) => {
        sec.classList.toggle("hidden", sec.id !== `page-${pageId}`);
      });

      document.querySelectorAll(".sidebar-nav .nav-item").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.page === pageId);
      });

      if (pageId === "overview") window.DengueGuardDashboard.renderOverview();
      if (pageId === "map") window.DengueGuardMap.initFullMap(true);
      if (pageId === "ai") window.DengueGuardDashboard.renderMlPage();
      if (pageId === "weather") window.DengueGuardDashboard.renderWeatherPage();
      if (pageId === "reports") window.DengueGuardDashboard.renderReportsPage();
      if (pageId === "prevention") window.DengueGuardDashboard.renderPreventionPage();
      if (pageId === "alerts") window.DengueGuardDashboard.renderAlertsPage();
    }

    closeMobileSidebar();
    closeAllPopovers();
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (window.lucide) window.lucide.createIcons();
  }

  function openMapForDistrict(divisionId) {
    navigateTo("map");
    setTimeout(() => window.DengueGuardMap.focusDivision(divisionId), 260);
  }

  function openAiForDistrict(divisionId) {
    navigateTo("ai");
    if (divisionId) {
      setTimeout(() => {
        const sel = document.getElementById("live-forecast-division");
        if (sel && Array.from(sel.options || []).some((o) => o.value === divisionId)) {
          sel.value = divisionId;
          window.DengueGuardDashboard.checkLiveForecast();
        }
      }, 80);
    }
  }

  async function loadLandingSnapshot() {
    const periodEl = document.getElementById("landing-snap-period");
    const casesEl = document.getElementById("landing-snap-cases");
    const highEl = document.getElementById("landing-snap-high");
    const deathsEl = document.getElementById("landing-snap-deaths");
    const reportsEl = document.getElementById("landing-snap-reports");
    if (!casesEl || !periodEl) return;

    try {
      const res = await fetch("/api/dashboard");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const s = data.summary || {};
      casesEl.textContent = Number(s.total_2026_ytd_division_cases || 0).toLocaleString();
      if (highEl) highEl.textContent = `${s.high_burden_divisions_count ?? 0} / 8`;
      if (deathsEl) deathsEl.textContent = Number(s.total_2026_ytd_division_deaths || 0).toLocaleString();
      if (reportsEl) reportsEl.textContent = Number(s.community_reports_count || 0).toLocaleString();
      periodEl.textContent = `Coverage: ${s.surveillance_coverage || "Archived DGHS Snapshot"}`;
    } catch {
      periodEl.textContent = "Verified surveillance summary temporarily unavailable";
      casesEl.textContent = "—";
      if (highEl) highEl.textContent = "—";
      if (deathsEl) deathsEl.textContent = "—";
      if (reportsEl) reportsEl.textContent = "—";
    }
  }

  function openWeatherForDistrict(divisionId) {
    navigateTo("weather");
    window.DengueGuardDashboard.renderWeatherPage(divisionId);
  }

  function toggleSidebarCollapse() {
    const sb = document.getElementById("sidebar");
    if (!sb) return;
    const isCollapsed = sb.classList.toggle("collapsed");
    localStorage.setItem(SIDEBAR_COLLAPSE_KEY, isCollapsed ? "1" : "0");
    setTimeout(() => window.DengueGuardMap.invalidateAll(), 180);
  }

  function restoreSidebarCollapse() {
    if (localStorage.getItem(SIDEBAR_COLLAPSE_KEY) === "1") {
      document.getElementById("sidebar")?.classList.add("collapsed");
    }
  }

  function toggleMobileSidebar() {
    document.getElementById("sidebar").classList.toggle("open");
    document.getElementById("sidebar-backdrop").classList.toggle("open");
  }

  function closeMobileSidebar() {
    document.getElementById("sidebar")?.classList.remove("open");
    document.getElementById("sidebar-backdrop")?.classList.remove("open");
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

  function formatDbBackendLabel(raw) {
    const val = String(raw || "").toLowerCase();
    if (val === "postgres" || val === "postgresql") return "PostgreSQL";
    if (val === "sqlite") return "SQLite";
    return "Surveillance DB";
  }

  function closeAllPopovers() {
    document.getElementById("notif-popover")?.classList.add("hidden");
    document.getElementById("profile-popover")?.classList.add("hidden");
    document.getElementById("global-search-dropdown")?.classList.add("hidden");
    const searchBox = document.getElementById("global-search-box");
    const searchBtn = document.getElementById("mobile-search-toggle");
    if (searchBox?.classList.contains("mobile-open")) {
      searchBox.classList.remove("mobile-open");
      searchBtn?.setAttribute("aria-expanded", "false");
    }
  }

  async function syncSystemHealth() {
    const dot = document.getElementById("topbar-freshness-dot");
    const pillText = document.getElementById("topbar-freshness-text");
    const sbTitle = document.getElementById("sidebar-runtime-title");
    const sbMeta = document.getElementById("sidebar-runtime-meta");

    try {
      const res = await fetch("/api/health");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const h = await res.json();
      if (h.status !== "ok") throw new Error("Backend status degraded");

      const dbLabel = formatDbBackendLabel(h.database_backend);
      const dsCount = Array.isArray(h.datasets) ? h.datasets.length : 0;
      const modelNote = h.models_ready ? "3 Models Ready" : "Models Pending";

      dot?.classList.remove("is-degraded");
      if (pillText) {
        pillText.textContent = `${dbLabel} · ${dsCount} Audited Datasets`;
      }
      if (sbTitle) {
        sbTitle.textContent = `Flask + ${dbLabel} Active`;
      }
      if (sbMeta) {
        const envLabel = h.environment === "production" ? "Production" : "Local";
        sbMeta.textContent = `${envLabel} · ${dsCount} datasets · ${modelNote}`;
      }
      return { ok: true, payload: h };
    } catch (err) {
      dot?.classList.add("is-degraded");
      if (pillText) pillText.textContent = "API Status Unavailable";
      if (sbTitle) sbTitle.textContent = "Health Check Unavailable";
      if (sbMeta) sbMeta.textContent = "Unable to verify backend runtime status.";
      return { ok: false, error: err.message };
    }
  }

  async function openSystemModal() {
    closeAllPopovers();
    const modal = document.getElementById("system-modal");
    const body = document.getElementById("system-modal-body");
    if (!modal || !body) return;
    modal.classList.remove("hidden");
    body.innerHTML = `
      <div class="factor-row">
        <div class="skeleton-stack">
          <div class="skeleton-line w-md"></div>
          <div class="skeleton-line"></div>
          <div class="skeleton-line w-sm"></div>
        </div>
      </div>
    `;

    const result = await syncSystemHealth();
    if (!result.ok) {
      body.innerHTML = `
        <div class="emergency-box">
          <strong>Health check failed:</strong> ${escapeHtml(result.error || "Service unreachable.")}
          <div class="state-actions">
            <button type="button" class="btn btn-ghost btn-sm" onclick="window.DengueGuardApp.openSystemModal()">Retry Health Check</button>
          </div>
        </div>
      `;
      return;
    }

    const h = result.payload;
    const dbLabel = formatDbBackendLabel(h.database_backend);
    body.innerHTML = `
      <div class="factor-row"><strong>Service:</strong> ${escapeHtml(h.service)} (${escapeHtml(String(h.status || "ok").toUpperCase())})</div>
      <div class="factor-row"><strong>Environment:</strong> ${escapeHtml(h.environment === "production" ? "Production" : "Development")}</div>
      <div class="factor-row"><strong>Database (${escapeHtml(dbLabel)}):</strong> ${h.database_ready ? "Connected" : "Unavailable"}</div>
      <div class="factor-row"><strong>ML Calibration Artifacts:</strong> ${h.models_ready ? "Manifest &amp; 3 Joblib Bundles Verified" : "Pending / Missing"}</div>
      <div class="factor-row"><strong>ADM1 GeoJSON Boundaries:</strong> ${h.geojson_available ? "Loaded (8 Divisions)" : "Missing"}</div>
      <div class="factor-row"><strong>Audited Datasets Tracked:</strong> ${(h.datasets || []).length} metadata records</div>
    `;
    if (window.lucide) window.lucide.createIcons();
  }

  function closeSystemModal() {
    document.getElementById("system-modal")?.classList.add("hidden");
  }

  function setupGlobalSearch() {
    const input = document.getElementById("global-search-input");
    const dropdown = document.getElementById("global-search-dropdown");
    const searchBox = document.getElementById("global-search-box");
    const mobileBtn = document.getElementById("mobile-search-toggle");
    if (!input || !dropdown) return;

    mobileBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      document.getElementById("notif-popover")?.classList.add("hidden");
      document.getElementById("profile-popover")?.classList.add("hidden");
      const isOpen = searchBox?.classList.toggle("mobile-open");
      mobileBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
      if (isOpen) {
        input.focus();
      } else {
        dropdown.classList.add("hidden");
      }
    });

    input.addEventListener("focus", () => {
      document.getElementById("notif-popover")?.classList.add("hidden");
      document.getElementById("profile-popover")?.classList.add("hidden");
    });

    input.addEventListener("input", () => {
      document.getElementById("notif-popover")?.classList.add("hidden");
      document.getElementById("profile-popover")?.classList.add("hidden");
      const q = input.value.trim().toLowerCase();
      if (!q) {
        dropdown.classList.add("hidden");
        return;
      }

      const matches = window.DengueGuardDashboard.DIVISIONS_LIST.filter((d) =>
        d.name.toLowerCase().includes(q)
      );

      if (matches.length === 0) {
        dropdown.innerHTML = `<div class="search-result-item"><span>No matching Bangladesh division</span></div>`;
      } else {
        dropdown.innerHTML = matches
          .map(
            (d) => `
            <div class="search-result-item" onclick="window.DengueGuardApp.openMapForDistrict('${d.id}')">
              <span><strong>${d.name} Division</strong></span>
              <span class="demo-chip chip-info">Open Map</span>
            </div>
          `
          )
          .join("");
      }
      dropdown.classList.remove("hidden");
    });

    // "/" shortcut focuses search when inside workspace
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && currentPage !== "landing" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
        e.preventDefault();
        input.focus();
      }
      if (e.key === "Escape") {
        closeAllPopovers();
        closeSystemModal();
      }
    });
  }

  function bindEvents() {
    document.querySelectorAll("[data-page]").forEach((el) => {
      el.addEventListener("click", () => navigateTo(el.dataset.page));
    });

    document.querySelectorAll("[data-map-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-map-filter]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        window.DengueGuardMap.setFilter(btn.dataset.mapFilter);
      });
    });

    document.getElementById("map-search-input")?.addEventListener("input", (e) => {
      window.DengueGuardMap.setSearch(e.target.value);
    });

    document.getElementById("map-toggle-reports")?.addEventListener("change", (e) => {
      window.DengueGuardMap.setShowCitizenPins(e.target.checked);
    });

    document.getElementById("map-reset-btn")?.addEventListener("click", () => {
      window.DengueGuardMap.resetView();
      showToast("Map view reset to Bangladesh");
    });

    document.querySelectorAll("[data-ml-scope]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-ml-scope]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        window.DengueGuardDashboard.setMlScope(btn.dataset.mlScope);
      });
    });

    document.getElementById("check-live-forecast-btn")?.addEventListener("click", () => {
      window.DengueGuardDashboard.checkLiveForecast();
    });

    document.getElementById("live-forecast-division")?.addEventListener("change", () => {
      window.DengueGuardDashboard.checkLiveForecast();
    });

    document.getElementById("live-forecast-horizon")?.addEventListener("change", () => {
      window.DengueGuardDashboard.checkLiveForecast();
    });

    document.getElementById("admin-login-form")?.addEventListener("submit", (e) => {
      window.DengueGuardDashboard.handleAdminLogin(e);
    });

    document.getElementById("admin-upload-form")?.addEventListener("submit", (e) => {
      window.DengueGuardDashboard.handleAdminUpload(e);
    });

    document.querySelectorAll("[data-alert-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-alert-filter]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        window.DengueGuardDashboard.renderAlertsPage(btn.dataset.alertFilter);
      });
    });

    document.getElementById("weather-location-select")?.addEventListener("change", (e) => {
      window.DengueGuardDashboard.renderWeatherPage(e.target.value);
    });

    document.getElementById("weather-refresh-btn")?.addEventListener("click", () => {
      const val = document.getElementById("weather-location-select")?.value || "dhaka";
      window.DengueGuardDashboard.renderWeatherPage(val, true);
    });

    document.getElementById("report-photo")?.addEventListener("change", (e) => {
      const file = e.target.files[0];
      const preview = document.getElementById("report-photo-preview");
      const meta = document.getElementById("report-photo-meta");
      const fname = document.getElementById("report-photo-filename");
      const errBox = document.getElementById("report-error-box");
      if (!file || !preview) {
        uploadedPhotoDataUrl = "";
        preview?.classList.add("hidden");
        meta?.classList.add("hidden");
        return;
      }
      const allowedTypes = ["image/png", "image/jpeg", "image/webp", "image/gif"];
      if (!allowedTypes.includes(String(file.type || "").toLowerCase())) {
        uploadedPhotoDataUrl = "";
        e.target.value = "";
        preview.classList.add("hidden");
        meta?.classList.add("hidden");
        if (errBox) {
          errBox.textContent = "Unsupported file format. Please upload PNG, JPEG, WebP, or GIF (SVG is disallowed).";
          errBox.classList.remove("hidden");
        }
        return;
      }
      if (file.size > 1.5 * 1024 * 1024) {
        uploadedPhotoDataUrl = "";
        e.target.value = "";
        preview.classList.add("hidden");
        meta?.classList.add("hidden");
        if (errBox) {
          errBox.textContent = "Selected image exceeds 1.5 MB. Please choose a smaller photo.";
          errBox.classList.remove("hidden");
        }
        return;
      }
      errBox?.classList.add("hidden");
      if (fname) {
        fname.textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
      }
      meta?.classList.remove("hidden");
      const reader = new FileReader();
      reader.onload = () => {
        uploadedPhotoDataUrl = reader.result;
        preview.src = uploadedPhotoDataUrl;
        preview.classList.remove("hidden");
      };
      reader.readAsDataURL(file);
    });

    document.getElementById("report-photo-clear")?.addEventListener("click", () => {
      uploadedPhotoDataUrl = "";
      const inputEl = document.getElementById("report-photo");
      if (inputEl) inputEl.value = "";
      document.getElementById("report-photo-preview")?.classList.add("hidden");
      document.getElementById("report-photo-meta")?.classList.add("hidden");
    });

    document.getElementById("report-address")?.addEventListener("input", (e) => {
      const counter = document.getElementById("report-address-count");
      if (counter) counter.textContent = `${e.target.value.length} / 180`;
    });

    document.getElementById("report-desc")?.addEventListener("input", (e) => {
      const counter = document.getElementById("report-desc-count");
      if (counter) counter.textContent = `${e.target.value.length} / 600`;
    });

    document.getElementById("reports-search-input")?.addEventListener("input", () => {
      window.DengueGuardDashboard.filterReports();
    });

    document.getElementById("reports-status-filter")?.addEventListener("change", () => {
      window.DengueGuardDashboard.filterReports();
    });

    document.getElementById("citizen-report-form")?.addEventListener("submit", async (e) => {
      const ok = await window.DengueGuardDashboard.handleReportSubmit(e, uploadedPhotoDataUrl);
      if (ok) uploadedPhotoDataUrl = "";
    });

    document.getElementById("notif-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      document.getElementById("profile-popover")?.classList.add("hidden");
      document.getElementById("notif-popover")?.classList.toggle("hidden");
    });

    document.getElementById("profile-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      document.getElementById("notif-popover")?.classList.add("hidden");
      document.getElementById("profile-popover")?.classList.toggle("hidden");
    });

    document.getElementById("system-modal")?.addEventListener("click", (e) => {
      if (e.target.id === "system-modal") closeSystemModal();
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".topbar-right") && !e.target.closest(".search-box")) {
        closeAllPopovers();
      }
    });

    setupGlobalSearch();
  }

  function init() {
    restoreSidebarCollapse();
    bindEvents();
    syncSystemHealth();
    window.DengueGuardDashboard.renderAlertsPage();
    navigateTo(getInitialPageFromQuery());
  }

  return {
    init,
    getInitialPageFromQuery,
    loadLandingSnapshot,
    syncSystemHealth,
    showToast,
    navigateTo,
    openMapForDistrict,
    openAiForDistrict,
    openWeatherForDistrict,
    toggleSidebarCollapse,
    toggleMobileSidebar,
    closeMobileSidebar,
    openSystemModal,
    closeSystemModal,
  };
})();

document.addEventListener("DOMContentLoaded", () => {
  window.DengueGuardApp.init();
});
