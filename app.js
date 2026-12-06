/* Ocean Stress Monitor - small client-side dashboard */
const WORLD_GEOJSON_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_admin_0_countries.geojson";
const TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const integerFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

let dashboardData = null;
let map = null;
let countryLayer = null;
let warmingChart = null;
let fishingChart = null;
let fishingByCode = new Map();
let protectedByCode = {};

const $ = (id) => document.getElementById(id);

function fmt(value, digits = 1) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "Not available";
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(Number(value));
}

function showError(message) {
  const box = $("errorBox");
  box.textContent = message;
  box.style.display = "block";
}

function countryCode(feature) {
  const p = feature.properties || {};
  const candidate = p.ADM0_A3 || p.ISO_A3 || p.ISO_A3_EH || p["ISO3166-1-Alpha-3"] || p.SOV_A3 || "";
  return String(candidate).toUpperCase();
}

function countryName(feature) {
  const p = feature.properties || {};
  return p.ADMIN || p.NAME_EN || p.NAME || p.name || "Country";
}

function mapValue(code, metric) {
  const fishing = fishingByCode.get(code) || {};
  const wdpa = protectedByCode[code] || {};
  if (metric === "marine_sites") return wdpa.marine_sites === undefined ? null : Number(wdpa.marine_sites);
  if (metric === "marine_area_km2") return wdpa.marine_area_km2 === undefined ? null : Number(wdpa.marine_area_km2);
  const value = fishing[metric];
  return value === null || value === undefined ? null : Number(value);
}

function metricLabel(metric) {
  return {
    fishing_hours_2016: "Fishing hours (2016)",
    fished_hours_2016: "Fished hours (2016)",
    diff_12_16: "Change in fishing hours (2012–2016)",
    marine_sites: "Marine / coastal WDPA records",
    marine_area_km2: "Marine WDPA area (km²)"
  }[metric] || metric;
}

function formatMetric(value, metric) {
  if (value === null || !Number.isFinite(value)) return "Not available";
  if (metric === "marine_area_km2") return `${fmt(value, 2)} km²`;
  if (metric === "marine_sites") return integerFormat.format(value);
  return `${fmt(value, 1)} hours`;
}

function quantile(sorted, fraction) {
  if (!sorted.length) return 0;
  const index = Math.max(0, Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * fraction)));
  return sorted[index];
}

function colorFor(value, metric, breaks) {
  if (value === null || !Number.isFinite(value)) return "#e5eceb";
  const positive = ["#e3f1ee", "#b9ddd3", "#78bbae", "#3d918c", "#155e68"];
  const diverging = ["#3976a6", "#91bad2", "#e7ece9", "#e7ad91", "#b84d37"];
  if (metric === "diff_12_16") {
    if (value < 0) {
      const fraction = Math.min(1, Math.abs(value) / (breaks.maxAbs || 1));
      return fraction > .66 ? diverging[0] : fraction > .33 ? diverging[1] : diverging[2];
    }
    const fraction = Math.min(1, value / (breaks.maxAbs || 1));
    return fraction > .66 ? diverging[4] : fraction > .33 ? diverging[3] : diverging[2];
  }
  if (value <= breaks.q1) return positive[0];
  if (value <= breaks.q2) return positive[1];
  if (value <= breaks.q3) return positive[2];
  if (value <= breaks.q4) return positive[3];
  return positive[4];
}

function currentBreaks(metric) {
  const values = [];
  if (!countryLayer) return { q1: 0, q2: 0, q3: 0, q4: 0, maxAbs: 1 };
  countryLayer.eachLayer(layer => {
    const value = mapValue(countryCode(layer.feature), metric);
    if (value !== null && Number.isFinite(value)) values.push(value);
  });
  values.sort((a, b) => a - b);
  return {
    q1: quantile(values, .2), q2: quantile(values, .4), q3: quantile(values, .6), q4: quantile(values, .8),
    maxAbs: Math.max(1, ...values.map(v => Math.abs(v)))
  };
}

function popupHtml(feature, metric) {
  const code = countryCode(feature);
  const name = countryName(feature);
  const fishing = fishingByCode.get(code) || {};
  const wdpa = protectedByCode[code] || {};
  const value = mapValue(code, metric);
  const rows = [
    [metricLabel(metric), formatMetric(value, metric)],
    ["Fishing hours (2012)", formatMetric(fishing.fishing_hours_2012, "hours")],
    ["Fishing hours (2016)", formatMetric(fishing.fishing_hours_2016, "hours")],
    ["Fished hours (2016)", formatMetric(fishing.fished_hours_2016, "hours")],
    ["Change 2012–2016", formatMetric(fishing.diff_12_16, "hours")],
    ["Fishing balance", fishing.balance || "Not available"],
    ["Marine / coastal WDPA records", fmt(wdpa.marine_sites, 0)],
    ["Marine WDPA area", wdpa.marine_area_km2 === undefined ? "Not available" : `${fmt(wdpa.marine_area_km2, 2)} km²`]
  ];
  return `<div class="popup-title">${escapeHtml(name)}${code ? ` (${escapeHtml(code)})` : ""}</div>` +
    rows.map(([label, val]) => `<div class="popup-row"><span>${escapeHtml(String(label))}</span><strong>${escapeHtml(String(val))}</strong></div>`).join("");
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[char]));
}

function updateLegend(metric, breaks) {
  const legend = $("mapLegend");
  if (metric === "diff_12_16") {
    legend.innerHTML = `<span><i class="swatch" style="background:#3976a6"></i> Decrease</span><span><i class="swatch" style="background:#e7ece9"></i> Near zero</span><span><i class="swatch" style="background:#b84d37"></i> Increase</span>`;
  } else {
    const colors = ["#e3f1ee", "#b9ddd3", "#78bbae", "#3d918c", "#155e68"];
    legend.innerHTML = colors.map((color, i) => `<i class="swatch" style="background:${color}" title="Class ${i + 1}"></i>`).join("") + `<span>Lower → higher</span><i class="swatch" style="background:#e5eceb"></i><span>No data</span>`;
  }
  $("mapMetricNote").textContent = metric === "marine_sites" || metric === "marine_area_km2"
    ? "Protected-area values are country aggregates from WDPA marine/coastal attribute records."
    : "Country shading represents the selected country-level fishing summary, not vessel locations.";
}

function updateMap() {
  if (!countryLayer) return;
  const metric = $("mapMetric").value;
  const breaks = currentBreaks(metric);
  countryLayer.setStyle(feature => ({
    fillColor: colorFor(mapValue(countryCode(feature), metric), metric, breaks),
    weight: .55, opacity: 1, color: "#ffffff", fillOpacity: .83
  }));
  countryLayer.eachLayer(layer => {
    const content = popupHtml(layer.feature, metric);
    if (layer.getPopup()) layer.setPopupContent(content);
    else layer.bindPopup(content);
  });
  updateLegend(metric, breaks);
}

async function initMap() {
  if (!window.L) throw new Error("Leaflet did not load. Check your internet connection and reload.");
  map = L.map("map", { scrollWheelZoom: false, worldCopyJump: true }).setView([18, 0], 2);
  L.tileLayer(TILE_URL, { maxZoom: 7, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
  const response = await fetch(WORLD_GEOJSON_URL);
  if (!response.ok) throw new Error(`Could not load country boundaries (${response.status}).`);
  const world = await response.json();
  countryLayer = L.geoJSON(world, {
    style: { color: "#fff", weight: .55, fillColor: "#dce7e5", fillOpacity: .85 },
    onEachFeature: (feature, layer) => {
      layer.bindPopup(popupHtml(feature, $("mapMetric").value));
      layer.on({ mouseover: event => event.target.setStyle({ weight: 1.7, color: "#0b3843", fillOpacity: .95 }), mouseout: () => updateMap() });
    }
  }).addTo(map);
  updateMap();
}

function renderKpis() {
  const rows = dashboardData.warming.rows;
  const latest = rows[rows.length - 1];
  $("kpiHeat").textContent = latest?.wo === null || latest?.wo === undefined ? "—" : `${fmt(latest.wo, 2)} ZJ`;
  $("kpiHeatFoot").textContent = `World-ocean series • ${latest?.year ?? ""}`;
  $("kpiFishing").textContent = integerFormat.format(dashboardData.fishing.length);
  const wdpa = dashboardData.wdpa;
  $("kpiWdpa").textContent = wdpa.available ? integerFormat.format(wdpa.marine_records || 0) : "Not loaded";
  $("kpiWdpaFoot").textContent = wdpa.available ? "Marine / coastal records in ZIP" : "Add the WDPA ZIP to data/";
  $("dataStatus").textContent = `${rows.length} annual heat records • ${dashboardData.fishing.length} fishing-country records • ${wdpa.available ? "WDPA archive read" : "WDPA archive missing"}`;
  if (wdpa.warning) showError(wdpa.warning);
}

function renderWarmingChart() {
  if (!window.Chart) throw new Error("Chart.js did not load. Check your internet connection and reload.");
  const rows = dashboardData.warming.rows;
  const makePoints = (valueKey, seKey) => rows.map(row => ({ x: row.year, y: row[valueKey], se: row[seKey] }));
  const context = $("warmingChart").getContext("2d");
  warmingChart = new Chart(context, {
    type: "line",
    data: { datasets: [
      { label: "WO", data: makePoints("wo", "wo_se"), borderColor: "#147a78", backgroundColor: "#147a78", borderWidth: 2.5, pointRadius: 0, tension: .2 },
      { label: "NH", data: makePoints("nh", "nh_se"), borderColor: "#e28a5e", backgroundColor: "#e28a5e", borderWidth: 2, pointRadius: 0, tension: .2 },
      { label: "SH", data: makePoints("sh", "sh_se"), borderColor: "#5785a1", backgroundColor: "#5785a1", borderWidth: 2, pointRadius: 0, tension: .2 }
    ]},
    options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 7 } }, tooltip: { callbacks: { afterBody: items => {
        const p = items[0]?.raw;
        return p && p.se !== null && p.se !== undefined ? `Standard error: ±${fmt(p.se, 2)} ZJ` : "";
      } } } },
      scales: { x: { type: "linear", title: { display: true, text: "Year" }, ticks: { maxTicksLimit: 8, callback: value => value } }, y: { title: { display: true, text: "Heat gain (ZJ)" }, grid: { color: "#edf2f1" } } }
    }
  });
}

function renderFishingChart() {
  const sorted = [...dashboardData.fishing].sort((a, b) => (b.fishing_hours_2016 || 0) - (a.fishing_hours_2016 || 0)).slice(0, 10);
  fishingChart = new Chart($("fishingChart").getContext("2d"), {
    type: "bar",
    data: { labels: sorted.map(d => d.country_name), datasets: [
      { label: "2012", data: sorted.map(d => d.fishing_hours_2012), backgroundColor: "#9fc9c1", borderRadius: 4 },
      { label: "2016", data: sorted.map(d => d.fishing_hours_2016), backgroundColor: "#1b7777", borderRadius: 4 }
    ]},
    options: { indexAxis: "y", responsive: true, maintainAspectRatio: false,
      plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 7 } }, tooltip: { callbacks: { label: item => `${item.dataset.label}: ${fmt(item.raw, 0)} hours` } } },
      scales: { x: { title: { display: true, text: "Hours" }, grid: { color: "#edf2f1" } }, y: { grid: { display: false } } }
    }
  });
}

async function start() {
  try {
    const response = await fetch("processed/dashboard_data.json", { cache: "no-store" });
    if (!response.ok) throw new Error("Prepared data not found. Run python app.py from the project folder.");
    dashboardData = await response.json();
    fishingByCode = new Map(dashboardData.fishing.map(row => [row.country_code, row]));
    protectedByCode = dashboardData.wdpa.countries || {};
    renderKpis();
    renderWarmingChart();
    renderFishingChart();
    await initMap();
    $("mapMetric").addEventListener("change", updateMap);
  } catch (error) {
    showError(error.message || String(error));
    $("dataStatus").textContent = "Dashboard could not finish loading.";
  }
}

start();
