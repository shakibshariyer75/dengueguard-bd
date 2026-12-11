/**
 * DengueGuard BD — Chart.js Visualization Module
 * Clean Inter typography, restrained gridlines, informative dark tooltips,
 * and consistent health-tech color tokens.
 */

window.DengueGuardCharts = (() => {
  const instances = {};

  if (window.Chart) {
    Chart.defaults.font.family = '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
    Chart.defaults.font.size = 12;
    Chart.defaults.color = "#64748B";
  }

  const TOOLTIP_STYLE = {
    backgroundColor: "#10243A",
    titleColor: "#FFFFFF",
    bodyColor: "#E2E8F0",
    padding: 10,
    cornerRadius: 8,
    displayColors: true,
  };

  function destroyIfExists(id) {
    if (instances[id]) {
      instances[id].destroy();
      delete instances[id];
    }
  }

  function renderDashboardCharts(dashboardData) {
    const divisions = dashboardData.divisions_2026 || [];
    const monthly = dashboardData.monthly_national || [];
    const weeklyNat = dashboardData.weekly_national || [];

    // 1. Observed Burden Distribution Doughnut (8 Divisions)
    const distCtx = document.getElementById("chart-risk-dist");
    if (distCtx) {
      destroyIfExists("riskDist");
      const counts = { "Very High": 0, High: 0, Moderate: 0, Low: 0 };
      divisions.forEach((d) => {
        if (counts[d.observed_burden_tier] !== undefined) {
          counts[d.observed_burden_tier]++;
        }
      });

      instances.riskDist = new Chart(distCtx, {
        type: "doughnut",
        data: {
          labels: ["Very High", "High", "Moderate", "Low"],
          datasets: [
            {
              data: [counts["Very High"], counts.High, counts.Moderate, counts.Low],
              backgroundColor: ["#DC2626", "#EA580C", "#D97706", "#16A34A"],
              borderWidth: 2,
              borderColor: "#FFFFFF",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "66%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 10, usePointStyle: true, padding: 14 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: {
                label: (ctx) => ` ${ctx.label}: ${ctx.parsed} of ${divisions.length || 8} division(s) (2026 YTD)`,
              },
            },
          },
        },
      });
    }

    // 2. National Weekly Dengue Admissions (2023-2025 DGHS)
    const trendCtx = document.getElementById("chart-dengue-trend");
    if (trendCtx && weeklyNat.length > 0) {
      destroyIfExists("dengueTrend");
      const weeks = Array.from({ length: 52 }, (_, i) => `W${String(i + 1).padStart(2, "0")}`);
      const getSeries = (yr) => {
        const map = {};
        weeklyNat.filter((r) => r.year === yr).forEach((r) => {
          map[r.week_num] = r.dengue_cases;
        });
        return weeks.map((_, idx) => (map[idx + 1] !== undefined ? map[idx + 1] : null));
      };

      instances.dengueTrend = new Chart(trendCtx, {
        type: "line",
        data: {
          labels: weeks,
          datasets: [
            {
              label: "2023 Weekly",
              data: getSeries(2023),
              borderColor: "#DC2626",
              backgroundColor: "rgba(220, 38, 38, 0.06)",
              tension: 0.3,
              borderWidth: 2,
              pointRadius: 0,
              pointHoverRadius: 4,
            },
            {
              label: "2024 Weekly",
              data: getSeries(2024),
              borderColor: "#D97706",
              tension: 0.3,
              borderWidth: 2,
              pointRadius: 0,
              pointHoverRadius: 4,
            },
            {
              label: "2025 Weekly",
              data: getSeries(2025),
              borderColor: "#2563EB",
              backgroundColor: "rgba(37, 99, 235, 0.09)",
              fill: true,
              tension: 0.3,
              borderWidth: 2.2,
              pointRadius: 0,
              pointHoverRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 10, usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: {
                label: (ctx) => ` ${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toLocaleString()} cases`,
              },
            },
          },
          scales: {
            y: {
              beginAtZero: true,
              grid: { color: "#EEF2F7" },
              border: { display: false },
              ticks: {
                callback: (v) => (v >= 1000 ? `${(v / 1000).toFixed(v % 1000 === 0 ? 0 : 1)}k` : v),
              },
            },
            x: { grid: { display: false }, ticks: { maxTicksLimit: 13 }, border: { display: false } },
          },
        },
      });
    }

    // 3. Monthly National Case Analysis (2023-2025)
    const monthlyCtx = document.getElementById("chart-monthly-analysis");
    if (monthlyCtx && monthly.length > 0) {
      destroyIfExists("monthlyAnalysis");
      const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      const byYear = (yr) => {
        const map = {};
        monthly.filter((r) => r.year === yr).forEach((r) => {
          map[r.month_num] = r.dengue_cases;
        });
        return months.map((_, idx) => map[idx + 1] ?? 0);
      };

      instances.monthlyAnalysis = new Chart(monthlyCtx, {
        type: "bar",
        data: {
          labels: months,
          datasets: [
            { label: "2023", data: byYear(2023), backgroundColor: "#DC2626", borderRadius: 4 },
            { label: "2024", data: byYear(2024), backgroundColor: "#D97706", borderRadius: 4 },
            { label: "2025", data: byYear(2025), backgroundColor: "#2563EB", borderRadius: 4 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 10, usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: {
                label: (ctx) => ` ${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toLocaleString()} cases`,
              },
            },
          },
          scales: {
            y: {
              beginAtZero: true,
              grid: { color: "#EEF2F7" },
              border: { display: false },
              ticks: {
                callback: (v) => (v >= 1000 ? `${(v / 1000).toFixed(v % 1000 === 0 ? 0 : 1)}k` : v),
              },
            },
            x: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }
  }

  function renderWeatherCharts(weatherPayload) {
    if (!weatherPayload || !weatherPayload.available || !weatherPayload.daily) {
      ["weatherTrends", "tempRange", "rainfall", "humidity"].forEach(destroyIfExists);
      return;
    }

    const daily = weatherPayload.daily;
    const labels = daily.map((d) => d.obs_date.slice(5));
    const tMean = daily.map((d) => d.t2m);
    const tMax = daily.map((d) => d.t2m_max);
    const tMin = daily.map((d) => d.t2m_min);
    const rain = daily.map((d) => d.precip_mm);
    const hum = daily.map((d) => d.rh2m);
    const divName = weatherPayload.division?.name || "Division";

    const wtCtx = document.getElementById("chart-weather-trends");
    if (wtCtx) {
      destroyIfExists("weatherTrends");
      instances.weatherTrends = new Chart(wtCtx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Mean Temp (°C)",
              data: tMean,
              borderColor: "#EA580C",
              backgroundColor: "rgba(234, 88, 12, 0.08)",
              tension: 0.3,
              yAxisID: "y",
              pointRadius: 2,
            },
            {
              label: "Relative Humidity (%)",
              data: hum,
              borderColor: "#0D9488",
              backgroundColor: "rgba(13, 148, 136, 0.08)",
              tension: 0.3,
              yAxisID: "y1",
              pointRadius: 2,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { position: "bottom", labels: { usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: {
                label: (ctx) => ` ${ctx.dataset.label}: ${Number(ctx.parsed.y).toFixed(1)}`,
              },
            },
          },
          scales: {
            y: { position: "left", grid: { color: "#EEF2F7" }, border: { display: false }, title: { display: true, text: "°C" } },
            y1: { position: "right", min: 20, max: 100, grid: { drawOnChartArea: false }, border: { display: false }, title: { display: true, text: "%" } },
            x: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }

    const trCtx = document.getElementById("chart-temp-risk");
    if (trCtx) {
      destroyIfExists("tempRange");
      instances.tempRange = new Chart(trCtx, {
        type: "line",
        data: {
          labels,
          datasets: [
            { label: "Max (°C)", data: tMax, borderColor: "#DC2626", tension: 0.28, pointRadius: 1.5, pointHoverRadius: 4 },
            { label: "Mean (°C)", data: tMean, borderColor: "#D97706", tension: 0.28, pointRadius: 1.5, pointHoverRadius: 4 },
            { label: "Min (°C)", data: tMin, borderColor: "#2563EB", tension: 0.28, pointRadius: 1.5, pointHoverRadius: 4 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { position: "bottom", labels: { usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${Number(ctx.parsed.y).toFixed(1)} °C` },
            },
          },
          scales: {
            y: { grid: { color: "#EEF2F7" }, border: { display: false }, title: { display: true, text: "°C" } },
            x: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }

    const rainCtx = document.getElementById("chart-rainfall");
    if (rainCtx) {
      destroyIfExists("rainfall");
      instances.rainfall = new Chart(rainCtx, {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: `${divName} Daily Rainfall (mm)`,
              data: rain,
              backgroundColor: "#2563EB",
              borderRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { position: "bottom", labels: { usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: { label: (ctx) => ` Rainfall: ${Number(ctx.parsed.y).toFixed(1)} mm` },
            },
          },
          scales: {
            y: { beginAtZero: true, grid: { color: "#EEF2F7" }, border: { display: false }, title: { display: true, text: "mm" } },
            x: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }

    const humCtx = document.getElementById("chart-humidity");
    if (humCtx) {
      destroyIfExists("humidity");
      instances.humidity = new Chart(humCtx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: `${divName} Relative Humidity (%)`,
              data: hum,
              borderColor: "#0D9488",
              backgroundColor: "rgba(13, 148, 136, 0.12)",
              fill: true,
              tension: 0.3,
              pointRadius: 2,
              pointHoverRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { position: "bottom", labels: { usePointStyle: true, padding: 12 } },
            tooltip: {
              ...TOOLTIP_STYLE,
              callbacks: { label: (ctx) => ` Relative Humidity: ${Number(ctx.parsed.y).toFixed(1)}%` },
            },
          },
          scales: {
            y: { min: 20, max: 100, grid: { color: "#EEF2F7" }, border: { display: false }, title: { display: true, text: "%" } },
            x: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }
  }

  function renderMlFeatureImportances(importances, permMap = null) {
    const ctx = document.getElementById("chart-ai-factors");
    if (!ctx) return;
    destroyIfExists("aiFactors");

    let labels = [];
    let values = [];
    let colors = [];
    let axisTitle = "Gini Importance (%)";

    if (permMap) {
      const entries = Object.entries(permMap)
        .sort((a, b) => b[1].mean_drop_pr_auc - a[1].mean_drop_pr_auc)
        .slice(0, 10);
      labels = entries.map(([k]) => k);
      values = entries.map(([, v]) => +(v.mean_drop_pr_auc * 100).toFixed(2));
      colors = entries.map(([, v]) => (v.group === "weather" ? "#0D9488" : "#2563EB"));
      axisTitle = "Permutation Drop in PR-AUC (×100)";
    } else if (importances) {
      const entries = Object.entries(importances).sort((a, b) => b[1] - a[1]);
      labels = entries.map(([k]) => k);
      values = entries.map(([, v]) => +(v * 100).toFixed(1));
      colors = labels.map((_, idx) => (idx < 4 ? "#2563EB" : "#0D9488"));
    } else {
      return;
    }

    instances.aiFactors = new Chart(ctx, {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: axisTitle,
            data: values,
            backgroundColor: colors,
            borderRadius: 5,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: TOOLTIP_STYLE },
        scales: {
          x: { beginAtZero: true, grid: { color: "#EEF2F7" }, title: { display: true, text: axisTitle } },
          y: { grid: { display: false } },
        },
      },
    });
  }

  function renderCalibrationChart(horizonCalData) {
    const ctx = document.getElementById("chart-calibration-curve");
    if (!ctx || !horizonCalData) return;
    destroyIfExists("calibrationCurve");

    const hold =
      horizonCalData.holdout_2024 ||
      horizonCalData.calibration_metadata?.holdout_2024 ||
      {};
    const rawC = hold.raw_rf?.curve;
    const sigC = hold.calibrated_sigmoid_rf?.curve;
    const isoC = hold.calibrated_isotonic_rf?.curve;
    if (!rawC || !sigC) return;

    const toPoints = (c) =>
      c.mean_predicted_prob.map((x, i) => ({ x, y: c.fraction_of_positives[i] }));

    const datasets = [
      {
        label: "Perfect Calibration",
        data: [{ x: 0, y: 0 }, { x: 1, y: 1 }],
        borderColor: "#94A3B8",
        borderDash: [5, 5],
        borderWidth: 1.5,
        pointRadius: 0,
      },
      {
        label: `Raw RF (Brier ${hold.raw_rf.brier_score})`,
        data: toPoints(rawC),
        borderColor: "#2563EB",
        backgroundColor: "#2563EB",
        tension: 0.15,
        pointRadius: 4,
      },
      {
        label: `Calibrated Sigmoid RF (Brier ${hold.calibrated_sigmoid_rf.brier_score})`,
        data: toPoints(sigC),
        borderColor: "#0D9488",
        backgroundColor: "#0D9488",
        tension: 0.15,
        pointRadius: 4,
      },
    ];

    if (isoC) {
      datasets.push({
        label: `Calibrated Isotonic RF (Brier ${hold.calibrated_isotonic_rf.brier_score})`,
        data: toPoints(isoC),
        borderColor: "#D97706",
        backgroundColor: "#D97706",
        tension: 0.15,
        pointRadius: 4,
      });
    }

    instances.calibrationCurve = new Chart(ctx, {
      type: "line",
      data: { datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { usePointStyle: true } }, tooltip: TOOLTIP_STYLE },
        scales: {
          x: { type: "linear", min: 0, max: 1, grid: { color: "#EEF2F7" }, title: { display: true, text: "Mean Predicted Probability" } },
          y: { type: "linear", min: 0, max: 1, grid: { color: "#EEF2F7" }, title: { display: true, text: "Observed Positive Fraction" } },
        },
      },
    });
  }

  return {
    renderDashboardCharts,
    renderWeatherCharts,
    renderMlFeatureImportances,
    renderCalibrationChart,
  };
})();
