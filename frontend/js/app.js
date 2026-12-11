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
      setTimeout(() => window.DengueGuardMap.invalidateAll(), 120);
    } else {
      landingView.classList.add("hidden");
      appShell.classList.remove("hidden");

      const crumb = document.getElementById("breadcrumb-current");
      if (crumb) crumb.textContent = PAGE_TITLES[pageId];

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

  function openAiForDistrict() {
    navigateTo("ai");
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

  function closeAllPopovers() {
    document.getElementById("notif-popover")?.classList.add("hidden");
    document.getElementById("profile-popover")?.classList.add("hidden");
    document.getElementById("global-search-dropdown")?.classList.add("hidden");
  }

  async function openSystemModal() {
    closeAllPopovers();
    const modal = document.getElementById("system-modal");
    const body = document.getElementById("system-modal-body");
    if (!modal || !body) return;
    modal.classList.remove("hidden");
    body.innerHTML = `<div class="factor-row">Checking <code>/api/health</code>...</div>`;

    try {
      const res = await fetch("/api/health");
      const h = await res.json();
      body.innerHTML = `
        <div class="factor-row"><strong>Service:</strong> ${h.service} (${h.status.toUpperCase()})</div>
        <div class="factor-row"><strong>SQLite Database:</strong> ${h.database_ready ? "Connected" : "Unavailable"}</div>
        <div class="factor-row"><strong>ADM1 GeoJSON Boundaries:</strong> ${h.geojson_available ? "Loaded (8 Divisions)" : "Missing"}</div>
        <div class="factor-row"><strong>Audited Datasets Tracked:</strong> ${(h.datasets || []).length} tables in SQLite</div>
      `;
    } catch (err) {
      body.innerHTML = `<div class="emergency-box">Health check failed: ${err.message}</div>`;
    }
    if (window.lucide) window.lucide.createIcons();
  }

  function closeSystemModal() {
    document.getElementById("system-modal")?.classList.add("hidden");
  }

  function setupGlobalSearch() {
    const input = document.getElementById("global-search-input");
    const dropdown = document.getElementById("global-search-dropdown");
    if (!input || !dropdown) return;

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
      if (!file || !preview) {
        uploadedPhotoDataUrl = "";
        preview?.classList.add("hidden");
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        uploadedPhotoDataUrl = reader.result;
        preview.src = uploadedPhotoDataUrl;
        preview.classList.remove("hidden");
      };
      reader.readAsDataURL(file);
    });

    document.getElementById("citizen-report-form")?.addEventListener("submit", async (e) => {
      await window.DengueGuardDashboard.handleReportSubmit(e, uploadedPhotoDataUrl);
      uploadedPhotoDataUrl = "";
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
    window.DengueGuardDashboard.renderAlertsPage();
    navigateTo(getInitialPageFromQuery());
  }

  return {
    init,
    getInitialPageFromQuery,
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
