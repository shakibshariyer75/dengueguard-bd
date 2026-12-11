/**
 * DengueGuard BD — Illustrative Demo Data Module
 * ------------------------------------------------------------------
 * DEMO MODE NOTICE:
 * All districts, case counts, weather series, AI factor weights, and
 * alerts in this file are ILLUSTRATIVE SAMPLE DATA created solely to
 * demonstrate frontend UI/UX workflows. They do NOT represent live
 * government surveillance, DGHS feeds, or trained ML predictions.
 *
 * Replace these objects with real Flask / API calls in future phases.
 */

window.DengueGuardData = {
  demoNotice: "DEMO MODE — Illustrative data, not official health surveillance.",
  lastUpdatedLabel: "Illustrative Snapshot · Updated 10 mins ago (Demo)",

  summaryKPIs: {
    totalReportedCases: 14820,
    casesDelta: "+11.4% vs prior 30-day sample",
    highRiskDistricts: 6,
    weatherRiskIndicator: "Elevated",
    weatherSummaryNote: "High monsoon-pattern humidity & rainfall (Sample)",
    baseCommunityReports: 42
  },

  districts: [
    {
      id: "dhaka",
      name: "Dhaka",
      division: "Dhaka",
      lat: 23.8103,
      lon: 90.4125,
      riskLevel: "Very High",
      riskScore: 88,
      sampleCases: 4620,
      weeklyChange: "+18%",
      tempC: 31.4,
      humidityPct: 84,
      rainfallMm: 142,
      envDensity: "High urban density & construction zones",
      factors: { temperature: 22, rainfall: 28, humidity: 19, historical: 23, environment: 8 },
      recentTrend: [410, 490, 580, 710, 860, 990]
    },
    {
      id: "chattogram",
      name: "Chattogram",
      division: "Chattogram",
      lat: 22.3569,
      lon: 91.7832,
      riskLevel: "Very High",
      riskScore: 84,
      sampleCases: 2340,
      weeklyChange: "+15%",
      tempC: 30.8,
      humidityPct: 86,
      rainfallMm: 178,
      envDensity: "Coastal rainfall & port drainage",
      factors: { temperature: 20, rainfall: 31, humidity: 21, historical: 18, environment: 10 },
      recentTrend: [220, 265, 310, 390, 455, 520]
    },
    {
      id: "barishal",
      name: "Barishal",
      division: "Barishal",
      lat: 22.7010,
      lon: 90.3535,
      riskLevel: "High",
      riskScore: 78,
      sampleCases: 1690,
      weeklyChange: "+12%",
      tempC: 30.5,
      humidityPct: 85,
      rainfallMm: 156,
      envDensity: "Riverine waterlogging & low drainage",
      factors: { temperature: 19, rainfall: 29, humidity: 22, historical: 19, environment: 11 },
      recentTrend: [150, 195, 240, 290, 330, 385]
    },
    {
      id: "gazipur",
      name: "Gazipur",
      division: "Dhaka",
      lat: 23.9999,
      lon: 90.4203,
      riskLevel: "High",
      riskScore: 74,
      sampleCases: 1180,
      weeklyChange: "+10%",
      tempC: 31.1,
      humidityPct: 81,
      rainfallMm: 124,
      envDensity: "Industrial peri-urban water storage",
      factors: { temperature: 21, rainfall: 24, humidity: 18, historical: 20, environment: 17 },
      recentTrend: [110, 140, 165, 200, 235, 260]
    },
    {
      id: "narayanganj",
      name: "Narayanganj",
      division: "Dhaka",
      lat: 23.6238,
      lon: 90.5000,
      riskLevel: "High",
      riskScore: 72,
      sampleCases: 940,
      weeklyChange: "+9%",
      tempC: 31.3,
      humidityPct: 82,
      rainfallMm: 118,
      envDensity: "Dense residential & industrial drains",
      factors: { temperature: 22, rainfall: 23, humidity: 18, historical: 21, environment: 16 },
      recentTrend: [95, 115, 138, 162, 185, 208]
    },
    {
      id: "coxsbazar",
      name: "Cox's Bazar",
      division: "Chattogram",
      lat: 21.4272,
      lon: 92.0058,
      riskLevel: "High",
      riskScore: 71,
      sampleCases: 820,
      weeklyChange: "+14%",
      tempC: 30.2,
      humidityPct: 87,
      rainfallMm: 195,
      envDensity: "Heavy coastal monsoon pooling",
      factors: { temperature: 18, rainfall: 33, humidity: 24, historical: 14, environment: 11 },
      recentTrend: [70, 92, 120, 148, 175, 215]
    },
    {
      id: "khulna",
      name: "Khulna",
      division: "Khulna",
      lat: 22.8456,
      lon: 89.5403,
      riskLevel: "Moderate",
      riskScore: 56,
      sampleCases: 610,
      weeklyChange: "+4%",
      tempC: 31.0,
      humidityPct: 79,
      rainfallMm: 88,
      envDensity: "Urban wards & rooftop reservoirs",
      factors: { temperature: 23, rainfall: 20, humidity: 20, historical: 19, environment: 18 },
      recentTrend: [75, 84, 92, 102, 112, 118]
    },
    {
      id: "cumilla",
      name: "Cumilla",
      division: "Chattogram",
      lat: 23.4607,
      lon: 91.1809,
      riskLevel: "Moderate",
      riskScore: 54,
      sampleCases: 540,
      weeklyChange: "+5%",
      tempC: 30.4,
      humidityPct: 80,
      rainfallMm: 94,
      envDensity: "Highway corridor & market drainage",
      factors: { temperature: 20, rainfall: 23, humidity: 21, historical: 18, environment: 18 },
      recentTrend: [62, 70, 82, 91, 104, 112]
    },
    {
      id: "jashore",
      name: "Jashore",
      division: "Khulna",
      lat: 23.1664,
      lon: 89.2081,
      riskLevel: "Moderate",
      riskScore: 49,
      sampleCases: 410,
      weeklyChange: "+2%",
      tempC: 31.6,
      humidityPct: 76,
      rainfallMm: 74,
      envDensity: "Semi-urban residential courtyards",
      factors: { temperature: 24, rainfall: 18, humidity: 19, historical: 17, environment: 22 },
      recentTrend: [58, 61, 66, 70, 74, 79]
    },
    {
      id: "mymensingh",
      name: "Mymensingh",
      division: "Mymensingh",
      lat: 24.7471,
      lon: 90.4203,
      riskLevel: "Moderate",
      riskScore: 47,
      sampleCases: 390,
      weeklyChange: "+3%",
      tempC: 29.8,
      humidityPct: 81,
      rainfallMm: 102,
      envDensity: "Institutional campuses & drains",
      factors: { temperature: 19, rainfall: 25, humidity: 23, historical: 16, environment: 17 },
      recentTrend: [50, 56, 61, 68, 73, 78]
    },
    {
      id: "rajshahi",
      name: "Rajshahi",
      division: "Rajshahi",
      lat: 24.3745,
      lon: 88.6042,
      riskLevel: "Moderate",
      riskScore: 44,
      sampleCases: 340,
      weeklyChange: "+1%",
      tempC: 32.5,
      humidityPct: 71,
      rainfallMm: 52,
      envDensity: "Stored household water drums",
      factors: { temperature: 26, rainfall: 14, humidity: 15, historical: 19, environment: 26 },
      recentTrend: [48, 52, 55, 58, 62, 64]
    },
    {
      id: "patuakhali",
      name: "Patuakhali",
      division: "Barishal",
      lat: 22.3596,
      lon: 90.3296,
      riskLevel: "Moderate",
      riskScore: 52,
      sampleCases: 430,
      weeklyChange: "+6%",
      tempC: 30.1,
      humidityPct: 84,
      rainfallMm: 138,
      envDensity: "Tidal canals & rainwater jars",
      factors: { temperature: 18, rainfall: 28, humidity: 25, historical: 15, environment: 14 },
      recentTrend: [45, 54, 65, 76, 88, 98]
    },
    {
      id: "tangail",
      name: "Tangail",
      division: "Dhaka",
      lat: 24.2513,
      lon: 89.9167,
      riskLevel: "Low",
      riskScore: 31,
      sampleCases: 190,
      weeklyChange: "-3%",
      tempC: 30.0,
      humidityPct: 74,
      rainfallMm: 48,
      envDensity: "Low-density semi-urban wards",
      factors: { temperature: 22, rainfall: 17, humidity: 19, historical: 18, environment: 24 },
      recentTrend: [38, 35, 34, 31, 29, 27]
    },
    {
      id: "bogura",
      name: "Bogura",
      division: "Rajshahi",
      lat: 24.8481,
      lon: 89.3730,
      riskLevel: "Low",
      riskScore: 28,
      sampleCases: 165,
      weeklyChange: "-4%",
      tempC: 30.9,
      humidityPct: 72,
      rainfallMm: 42,
      envDensity: "Moderate drainage coverage",
      factors: { temperature: 24, rainfall: 16, humidity: 18, historical: 17, environment: 25 },
      recentTrend: [33, 30, 29, 27, 25, 24]
    },
    {
      id: "sylhet",
      name: "Sylhet",
      division: "Sylhet",
      lat: 24.8949,
      lon: 91.8687,
      riskLevel: "Low",
      riskScore: 34,
      sampleCases: 210,
      weeklyChange: "0%",
      tempC: 28.4,
      humidityPct: 83,
      rainfallMm: 165,
      envDensity: "Fast runoff terrain reduces stagnation",
      factors: { temperature: 14, rainfall: 32, humidity: 26, historical: 12, environment: 16 },
      recentTrend: [34, 36, 35, 35, 36, 34]
    },
    {
      id: "rangpur",
      name: "Rangpur",
      division: "Rangpur",
      lat: 25.7439,
      lon: 89.2752,
      riskLevel: "Low",
      riskScore: 24,
      sampleCases: 120,
      weeklyChange: "-5%",
      tempC: 29.1,
      humidityPct: 73,
      rainfallMm: 38,
      envDensity: "Cooler nights & lower urban density",
      factors: { temperature: 19, rainfall: 16, humidity: 20, historical: 15, environment: 30 },
      recentTrend: [25, 23, 21, 20, 18, 17]
    },
    {
      id: "dinajpur",
      name: "Dinajpur",
      division: "Rangpur",
      lat: 25.6279,
      lon: 88.6332,
      riskLevel: "Low",
      riskScore: 21,
      sampleCases: 95,
      weeklyChange: "-6%",
      tempC: 29.4,
      humidityPct: 70,
      rainfallMm: 32,
      envDensity: "Lower transmission baseline",
      factors: { temperature: 21, rainfall: 15, humidity: 18, historical: 14, environment: 32 },
      recentTrend: [21, 19, 18, 16, 15, 14]
    },
    {
      id: "moulvibazar",
      name: "Moulvibazar",
      division: "Sylhet",
      lat: 24.4829,
      lon: 91.7774,
      riskLevel: "Low",
      riskScore: 27,
      sampleCases: 130,
      weeklyChange: "-2%",
      tempC: 28.6,
      humidityPct: 80,
      rainfallMm: 128,
      envDensity: "Sloped terrain & dispersed settlements",
      factors: { temperature: 16, rainfall: 29, humidity: 24, historical: 13, environment: 18 },
      recentTrend: [24, 23, 22, 22, 21, 20]
    }
  ],

  monthlyTrend: {
    labels: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    currentSample: [190, 145, 130, 185, 420, 980, 2150, 3290, 3680, 2410, 940, 300],
    previousSample: [140, 110, 95, 150, 310, 740, 1690, 2650, 2940, 2080, 820, 250]
  },

  weeklyForecastTrend: {
    labels: ["Wk -5", "Wk -4", "Wk -3", "Wk -2", "Wk -1", "Current (Demo)"],
    cases: [1320, 1560, 1890, 2280, 2610, 2940],
    projectedBand: [1350, 1610, 1960, 2340, 2720, 3120]
  },

  weatherTimeSeries: {
    labels: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Next Mon", "Next Tue", "Next Wed"],
    tempBaseline: [30.2, 30.8, 31.1, 30.5, 29.9, 30.4, 31.0, 31.5, 31.2, 30.7],
    rainBaseline: [12, 24, 38, 19, 8, 29, 44, 31, 15, 22],
    humidityBaseline: [78, 81, 86, 83, 79, 84, 88, 85, 80, 82]
  },

  tempVsRiskCurve: {
    labels: ["22°C", "24°C", "26°C", "28°C", "30°C", "32°C", "34°C", "36°C"],
    riskIndex: [22, 34, 52, 74, 86, 89, 68, 45]
  },

  sampleReports: [
    {
      id: "RPT-104",
      reporter: "Farhana Rahman",
      district: "Dhaka",
      address: "Mirpur-10, Road 4 Drainage Culvert",
      category: "Clogged Drain",
      description: "Rainwater stagnating for 5 days near market corner with visible larvae.",
      status: "Pending Review (Demo)",
      createdAt: "Today, 09:40 AM",
      photoDataUrl: ""
    },
    {
      id: "RPT-103",
      reporter: "Anonymous Citizen",
      district: "Chattogram",
      address: "Agrabad Commercial Area, Open Basement",
      category: "Construction Site",
      description: "Uncovered concrete curing pit holding rainwater after yesterday's shower.",
      status: "Flagged for Cleanup (Demo)",
      createdAt: "Yesterday, 04:15 PM",
      photoDataUrl: ""
    },
    {
      id: "RPT-102",
      reporter: "Tanvir Ahmed",
      district: "Barishal",
      address: "Nathullabad Bus Stand Side Lane",
      category: "Stagnant Water",
      description: "Blocked roadside gutter and discarded plastic drums collecting rainwater.",
      status: "Community Verified (Demo)",
      createdAt: "2 days ago",
      photoDataUrl: ""
    }
  ],

  sampleAlerts: [
    {
      id: "ALT-01",
      type: "High-Risk Area",
      severity: "Very High",
      district: "Dhaka",
      title: "Elevated Transmission Cluster Simulated in Dhaka Urban Wards",
      message: "Illustrative 14-day rainfall buildup combined with high urban density places Dhaka in the Very High demo alert tier.",
      action: "Coordinate ward-level larviciding, roof-tank inspection, and community drain clearance.",
      timestamp: "Sample Alert · 18 mins ago",
      unread: true
    },
    {
      id: "ALT-02",
      type: "Weather Warning",
      severity: "Very High",
      district: "Chattogram",
      title: "Monsoon Rainfall & 86% Humidity Trigger (Demo)",
      message: "Simulated coastal rainfall (178 mm) and warm temperatures (30.8°C) create favorable Aedes breeding windows over the next 10–14 days.",
      action: "Clear clogged port/market drains and distribute stagnant-water advisories.",
      timestamp: "Sample Alert · 1 hour ago",
      unread: true
    },
    {
      id: "ALT-03",
      type: "High-Risk Area",
      severity: "High",
      district: "Barishal",
      title: "Rising Weekly Case Velocity in Barishal Division (Demo)",
      message: "Sample weekly indicators show +12% upward momentum alongside persistent humidity above 84%.",
      action: "Increase community awareness messaging and check household rainwater barrels.",
      timestamp: "Sample Alert · 3 hours ago",
      unread: true
    },
    {
      id: "ALT-04",
      type: "Community Report",
      severity: "Moderate",
      district: "Gazipur",
      title: "Cluster of 4 Citizen Breeding Reports Near Construction Zones",
      message: "Demo community submissions highlight uncovered water drums and stagnant site puddles.",
      action: "Notify local municipal sanitation team for site inspection and larvicide treatment.",
      timestamp: "Sample Alert · Yesterday",
      unread: false
    },
    {
      id: "ALT-05",
      type: "Weather Warning",
      severity: "High",
      district: "Cox's Bazar",
      title: "Heavy Rain Accumulation Advisory (Demo)",
      message: "Simulated 195 mm rainfall total increases standing-water accumulation risk in low-lying neighborhoods.",
      action: "Issue SMS/community reminders to empty outdoor buckets, tires, and tarps.",
      timestamp: "Sample Alert · Yesterday",
      unread: false
    }
  ],

  recentActivity: [
    { icon: "alert-triangle", text: "Very High demo risk threshold reached in Dhaka & Chattogram", time: "18m ago", tone: "danger" },
    { icon: "cloud-rain", text: "Illustrative weather update: 86% humidity in coastal districts", time: "1h ago", tone: "warning" },
    { icon: "map-pin", text: "Citizen report #RPT-104 logged for Mirpur-10 Clogged Drain", time: "3h ago", tone: "info" },
    { icon: "shield-check", text: "Prevention checklist updated for household water containers", time: "Yesterday", tone: "success" }
  ],

  preventionChecklist: [
    { id: "chk-1", title: "Empty & scrub flowerpots, vases, and plant saucers", frequency: "Every 3 days" },
    { id: "chk-2", title: "Drain refrigerator drip trays & AC condenser buckets", frequency: "Weekly" },
    { id: "chk-3", title: "Cover rooftop water tanks and stored water drums tightly", frequency: "Always" },
    { id: "chk-4", title: "Clear leaves and plastic debris from balcony & roof drains", frequency: "Weekly" },
    { id: "chk-5", title: "Remove or invert discarded tires, coconut shells, and bottles", frequency: "Weekly" },
    { id: "chk-6", title: "Check construction puddles or yard depressions after rainfall", frequency: "After every rain" }
  ]
};
