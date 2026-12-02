"""Generates the static zero-backend Leaflet Public Atlas and open GeoJSON exports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import Template

from ecositing.models import AppConfig, CarbonFootprint, SiteAudit

ATLAS_HTML_TEMPLATE = Template(
    r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>EcoSiting Public Atlas — {{ config.region.name }}</title>
  <link
    rel="stylesheet"
    href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
    integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="
    crossorigin=""
  />
  <style>
    :root {
      --bg: #0f1720;
      --panel: #16222f;
      --card: #1d2d3e;
      --border: #2a4056;
      --text: #e8f0f7;
      --muted: #9bb1c5;
      --accent: #38bdf8;
      --green: #34d399;
      --amber: #fbbf24;
      --orange: #fb923c;
      --red: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      display: flex;
      flex-direction: column;
      height: 100vh;
      overflow: hidden;
    }
    header {
      background: var(--panel);
      border-bottom: 1px solid var(--border);
      padding: 10px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    header h1 {
      margin: 0;
      font-size: 1.08rem;
      font-weight: 700;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .badge {
      font-size: 0.72rem;
      font-weight: 600;
      padding: 3px 8px;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.16);
      color: var(--green);
      border: 1px solid rgba(52, 211, 153, 0.35);
    }
    .header-meta {
      font-size: 0.8rem;
      color: var(--muted);
      display: flex;
      gap: 14px;
      align-items: center;
      flex-wrap: wrap;
    }
    .layout {
      display: grid;
      grid-template-columns: 420px 1fr;
      flex: 1;
      min-height: 0;
    }
    @media (max-width: 900px) {
      .layout { grid-template-columns: 1fr; grid-template-rows: 50vh 1fr; }
    }
    aside {
      background: var(--panel);
      border-right: 1px solid var(--border);
      overflow-y: auto;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    #map { width: 100%; height: 100%; min-height: 360px; }
    .section-title {
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      margin: 0 0 8px 0;
    }
    .site-list { display: flex; flex-direction: column; gap: 8px; }
    .site-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      cursor: pointer;
      transition: border-color 0.15s ease, transform 0.12s ease;
    }
    .site-card:hover { border-color: var(--accent); transform: translateY(-1px); }
    .site-card.active { border-color: var(--green); box-shadow: 0 0 0 1px var(--green); }
    .site-card-top {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 8px;
    }
    .site-name { font-weight: 650; font-size: 0.92rem; line-height: 1.25; }
    .score-pill {
      font-weight: 700;
      font-size: 0.78rem;
      padding: 3px 8px;
      border-radius: 999px;
      white-space: nowrap;
    }
    .tier-Critical { background: rgba(248, 113, 113, 0.2); color: var(--red); border: 1px solid rgba(248, 113, 113, 0.45); }
    .tier-High { background: rgba(251, 146, 60, 0.2); color: var(--orange); border: 1px solid rgba(251, 146, 60, 0.45); }
    .tier-Moderate { background: rgba(251, 191, 36, 0.2); color: var(--amber); border: 1px solid rgba(251, 191, 36, 0.45); }
    .tier-Low { background: rgba(52, 211, 153, 0.2); color: var(--green); border: 1px solid rgba(52, 211, 153, 0.45); }
    .site-sub { font-size: 0.78rem; color: var(--muted); margin-top: 5px; }
    .detail-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .detail-box h2 { margin: 0; font-size: 1rem; }
    .kpi-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }
    .kpi {
      background: rgba(15, 23, 32, 0.55);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
    }
    .kpi-label { font-size: 0.7rem; color: var(--muted); text-transform: uppercase; }
    .kpi-value { font-size: 0.95rem; font-weight: 700; margin-top: 2px; }
    .pillar { margin-bottom: 7px; }
    .pillar-head {
      display: flex;
      justify-content: space-between;
      font-size: 0.8rem;
      margin-bottom: 3px;
    }
    .bar-bg {
      background: rgba(255, 255, 255, 0.08);
      height: 7px;
      border-radius: 999px;
      overflow: hidden;
    }
    .bar-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--green), var(--amber), var(--red)); }
    .species-chip {
      display: inline-block;
      font-size: 0.74rem;
      padding: 3px 8px;
      margin: 2px 4px 2px 0;
      border-radius: 6px;
      background: rgba(56, 189, 248, 0.14);
      border: 1px solid rgba(56, 189, 248, 0.35);
      color: #bae6fd;
    }
    ul.compact {
      margin: 0;
      padding-left: 18px;
      font-size: 0.8rem;
      color: #d3e1ee;
      line-height: 1.4;
    }
    ul.compact li { margin-bottom: 5px; }
    .btn {
      display: inline-block;
      text-align: center;
      text-decoration: none;
      background: var(--green);
      color: #072219;
      font-weight: 700;
      font-size: 0.82rem;
      padding: 8px 12px;
      border-radius: 8px;
    }
    .btn:hover { filter: brightness(1.06); }
    footer {
      background: #0b1118;
      border-top: 1px solid var(--border);
      padding: 6px 16px;
      font-size: 0.74rem;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
    }
    .footprint-badge { color: var(--green); font-weight: 600; }
    .swatch {
      display: inline-block;
      vertical-align: middle;
      margin-right: 6px;
    }
    .swatch-dot {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      border: 1.5px solid #0f1720;
    }
    .swatch-ring {
      width: 12px;
      height: 12px;
      border-radius: 50%;
      border: 2px dashed #fb923c;
      background: rgba(251, 146, 60, 0.14);
    }
    .swatch-line {
      width: 15px;
      height: 3px;
      border-radius: 2px;
    }
    .swatch-poly {
      width: 13px;
      height: 11px;
      border-radius: 2px;
    }
    .map-legend {
      background: rgba(15, 23, 32, 0.92);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      font-size: 0.75rem;
      line-height: 1.45;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
      min-width: 195px;
    }
    .map-legend h4 {
      margin: 0 0 6px 0;
      font-size: 0.72rem;
      text-transform: uppercase;
      letter-spacing: 0.07em;
      color: var(--muted);
    }
    .legend-row {
      display: flex;
      align-items: center;
      gap: 6px;
      margin-bottom: 3px;
    }
    .legend-sep {
      border: 0;
      border-top: 1px solid var(--border);
      margin: 7px 0;
    }
    .leaflet-control-layers {
      background: rgba(255, 255, 255, 0.96) !important;
      border-radius: 10px !important;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25) !important;
      padding: 6px 8px !important;
      font-size: 0.8rem;
    }
    .leaflet-control-layers-overlays label {
      display: flex;
      align-items: center;
      gap: 4px;
      margin: 3px 0;
    }
  </style>
</head>
<body>
  <header>
    <h1>
      🌿 EcoSiting Public Atlas — {{ config.region.name }}
      <span class="badge">Open Source · AGPL-3.0 / CC-BY-4.0</span>
    </h1>
    <div class="header-meta">
      <span>Sites Audited: <strong id="site-count">0</strong></span>
      <span>eGRID: <strong>{{ config.region.egrid_subregion }}</strong></span>
      <span>Buffer: <strong>{{ config.region.analysis_buffer_km }} km</strong></span>
    </div>
  </header>

  <div class="layout">
    <aside>
      <div>
        <p class="section-title">Audited Sites (Ranked by Ecological Sensitivity)</p>
        <div id="site-list" class="site-list"></div>
      </div>

      <div id="site-detail" class="detail-box">
        <p style="margin:0;color:var(--muted);font-size:0.86rem;">Select a site from the list or map to inspect wetlands, watersheds, priority species, EPA permits, and public-hearing questions.</p>
      </div>
    </aside>

    <main id="map"></main>
  </div>

  <footer>
    <span class="footprint-badge" id="footprint-badge">
      ⚡ Self-Audited Compute Footprint: loading...
    </span>
    <span>
      Public Data: USGS NLDI &amp; PAD-US · USFWS NWI &amp; Critical Habitat · GBIF · iNaturalist · EPA ECHO &amp; eGRID · OpenStreetMap
    </span>
  </footer>

  <script
    src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
    crossorigin=""
  ></script>
  <script>
    const ATLAS_DATA = {{ bundle_json | safe }};

    function tierColor(tier) {
      if (tier === "Critical") return "#f87171";
      if (tier === "High") return "#fb923c";
      if (tier === "Moderate") return "#fbbf24";
      return "#34d399";
    }

    const map = L.map("map", {
      center: ATLAS_DATA.region.center,
      zoom: ATLAS_DATA.region.default_zoom
    });

    const topoBase = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri — Esri, USGS, NOAA",
      maxZoom: 19
    }).addTo(map);

    const usgsTopoBase = L.tileLayer("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles courtesy of the U.S. Geological Survey (Public Domain)",
      maxZoom: 16
    });

    const lightGrayBase = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri",
      maxZoom: 16
    });

    const satBase = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri",
      maxZoom: 19
    });

    const sitesLayer = L.layerGroup().addTo(map);
    const buffersLayer = L.layerGroup().addTo(map);
    const flowLayer = L.layerGroup().addTo(map);
    const wetlandsLayer = L.layerGroup().addTo(map);
    const critHabLayer = L.layerGroup().addTo(map);
    const protectedLayer = L.layerGroup().addTo(map);
    const speciesLayer = L.layerGroup().addTo(map);

    L.control.layers(
      {
        "Topographic Map (Esri)": topoBase,
        "USGS National Map Topo": usgsTopoBase,
        "Light Gray Canvas": lightGrayBase,
        "Satellite Imagery": satBase
      },
      {
        '<span class="swatch swatch-dot" style="background:#f87171;"></span>Audited Sites': sitesLayer,
        '<span class="swatch swatch-ring"></span>Ecological Buffers (3 km)': buffersLayer,
        '<span class="swatch swatch-line" style="background:#0284c7;"></span>Downstream Rivers (USGS NLDI)': flowLayer,
        '<span class="swatch swatch-poly" style="background:rgba(20,184,166,0.45);border:1.5px solid #0d9488;"></span>Wetlands (USFWS NWI)': wetlandsLayer,
        '<span class="swatch swatch-poly" style="background:rgba(239,68,68,0.32);border:1.5px solid #dc2626;"></span>Critical Habitat (USFWS)': critHabLayer,
        '<span class="swatch swatch-poly" style="background:rgba(34,197,94,0.32);border:1.5px solid #15803d;"></span>Protected Lands (USGS PAD-US)': protectedLayer,
        '<span class="swatch swatch-dot" style="background:#eab308;border-color:#ca8a04;"></span>Priority &amp; Threatened Species': speciesLayer
      },
      { collapsed: false }
    ).addTo(map);

    const legend = L.control({ position: "bottomright" });
    legend.onAdd = function () {
      const div = L.DomUtil.create("div", "map-legend");
      div.innerHTML = `
        <h4>Sensitivity Risk Tier</h4>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#f87171;"></span><strong>Critical</strong> (75–100)</div>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#fb923c;"></span><strong>High</strong> (55–74)</div>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#fbbf24;"></span><strong>Moderate</strong> (35–54)</div>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#34d399;"></span><strong>Low</strong> (0–34)</div>
        <hr class="legend-sep" />
        <h4>Ecological Layers</h4>
        <div class="legend-row"><span class="swatch swatch-poly" style="background:rgba(20,184,166,0.45);border:1.5px solid #0d9488;"></span>USFWS NWI Wetlands</div>
        <div class="legend-row"><span class="swatch swatch-poly" style="background:rgba(34,197,94,0.32);border:1.5px solid #15803d;"></span>USGS PAD-US Protected Lands</div>
        <div class="legend-row"><span class="swatch swatch-poly" style="background:rgba(239,68,68,0.32);border:1.5px solid #dc2626;"></span>USFWS Critical Habitat</div>
        <div class="legend-row"><span class="swatch swatch-line" style="background:#0284c7;"></span>Downstream River Trace</div>
        <div class="legend-row"><span class="swatch swatch-ring"></span>3 km Ecological Buffer</div>
        <hr class="legend-sep" />
        <h4>Biodiversity Sightings</h4>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#eab308;border-color:#facc15;"></span>Priority / Endemic Species</div>
        <div class="legend-row"><span class="swatch swatch-dot" style="background:#0ea5e9;border-color:#38bdf8;"></span>Other Threatened Taxa</div>
      `;
      return div;
    };
    legend.addTo(map);

    const fp = ATLAS_DATA.footprint;
    if (fp) {
      document.getElementById("footprint-badge").textContent =
        `⚡ Self-Audited Run Footprint: ${fp.energy_wh.toFixed(4)} Wh · ${fp.co2_grams.toFixed(4)} g CO2e · ${fp.water_ml.toFixed(2)} mL H2O (${fp.duration_seconds}s · ${fp.tracker_mode})`;
    }

    document.getElementById("site-count").textContent = ATLAS_DATA.audits.length;

    const listEl = document.getElementById("site-list");
    const detailEl = document.getElementById("site-detail");
    const markersById = {};

    function renderDetail(audit) {
      document.querySelectorAll(".site-card").forEach(el => {
        el.classList.toggle("active", el.dataset.siteId === audit.site.site_id);
      });

      const pillarsHtml = audit.score.pillars.map(p => {
        const pct = Math.min(100, Math.round((p.score / Math.max(1, p.max_score)) * 100));
        return `
          <div class="pillar">
            <div class="pillar-head">
              <span>${p.label}</span>
              <strong>${p.score.toFixed(1)} / ${p.max_score.toFixed(0)}</strong>
            </div>
            <div class="bar-bg"><div class="bar-fill" style="width:${pct}%"></div></div>
          </div>`;
      }).join("");

      const speciesHtml = audit.biodiversity.priority_species_matches.length
        ? audit.biodiversity.priority_species_matches.map(s =>
            `<span class="species-chip" title="${s.status} — ${s.habitat}">${s.common_name} (<em>${s.scientific_name}</em>: ${s.observation_count})</span>`
          ).join("")
        : `<span style="font-size:0.78rem;color:var(--muted)">No priority watchlist species yet logged in GBIF/iNaturalist inside this buffer (field survey still recommended).</span>`;

      const gapsHtml = audit.score.data_gaps.map(g => `<li>${g}</li>`).join("");
      const leversHtml = audit.score.mitigation_levers.slice(0, 3).map(l => `<li>${l}</li>`).join("");

      detailEl.innerHTML = `
        <div class="site-card-top">
          <h2>${audit.site.name}</h2>
          <span class="score-pill tier-${audit.score.risk_tier}">${audit.score.total_score.toFixed(1)} · ${audit.score.risk_tier}</span>
        </div>
        <div style="font-size:0.78rem;color:var(--muted)">
          ${audit.site.site_type.replaceAll("_", " ")} · ${audit.site.status.replaceAll("_", " ")} · ${audit.site.lat.toFixed(4)}, ${audit.site.lon.toFixed(4)}
        </div>
        <div class="kpi-grid">
          <div class="kpi">
            <div class="kpi-label">Watershed (HUC-12)</div>
            <div class="kpi-value">${audit.watershed.huc12_name || "Unknown"}</div>
            <div style="font-size:0.7rem;color:var(--muted)">${audit.watershed.basin_name || ""}</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Wetlands in ${audit.buffer_km} km</div>
            <div class="kpi-value">${audit.watershed.wetland_acres_in_buffer.toLocaleString()} ac</div>
            <div style="font-size:0.7rem;color:var(--muted)">${audit.watershed.wetland_count} NWI polygons</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">GBIF / iNat Species</div>
            <div class="kpi-value">${audit.biodiversity.gbif_unique_species} / ${audit.biodiversity.inat_unique_species}</div>
            <div style="font-size:0.7rem;color:var(--muted)">${audit.biodiversity.gbif_total_occurrences.toLocaleString()} GBIF obs</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Nearest Protected Land</div>
            <div class="kpi-value">${audit.protected_areas.nearest_distance_km !== null ? audit.protected_areas.nearest_distance_km.toFixed(2) + " km" : "> 5 km"}</div>
            <div style="font-size:0.7rem;color:var(--muted)">${audit.protected_areas.nearest_name || "None within 5 km"}</div>
          </div>
        </div>
        <div>
          <p class="section-title">4-Pillar Ecological Sensitivity</p>
          ${pillarsHtml}
        </div>
        <div>
          <p class="section-title">Confirmed Priority &amp; Endemic Species</p>
          <div>${speciesHtml}</div>
        </div>
        <div>
          <p class="section-title">Public Hearing Questions (Data Gaps)</p>
          <ul class="compact">${gapsHtml}</ul>
        </div>
        <div>
          <p class="section-title">Net-Positive Mitigation Levers</p>
          <ul class="compact">${leversHtml}</ul>
        </div>
        <a class="btn" href="briefs/${audit.site.site_id}.md" target="_blank" rel="noopener">
          📄 Open Full Citation-Backed Markdown Dossier
        </a>
      `;
    }

    ATLAS_DATA.audits.forEach((audit, idx) => {
      const color = tierColor(audit.score.risk_tier);

      // Buffer polygon
      if (audit.buffer_geojson) {
        L.geoJSON(audit.buffer_geojson, {
          style: { color, weight: 1.5, dashArray: "5,5", fillColor: color, fillOpacity: 0.07 }
        }).addTo(buffersLayer);
      }

      // Downstream USGS NLDI flowlines
      if (audit.watershed.downstream_flowline_geojson) {
        L.geoJSON(audit.watershed.downstream_flowline_geojson, {
          style: { color: "#0284c7", weight: 2.5, opacity: 0.85 }
        }).bindTooltip(`Downstream flowpath from ${audit.site.name}`).addTo(flowLayer);
      }

      // NWI Wetlands
      (audit.watershed.wetland_geometries_geojson || []).forEach(feat => {
        L.geoJSON(feat, {
          style: { color: "#0d9488", weight: 0.8, fillColor: "#14b8a6", fillOpacity: 0.32 }
        }).bindPopup(`<strong>${feat.properties.wetland_type}</strong><br/>${feat.properties.acres} acres (USFWS NWI)`).addTo(wetlandsLayer);
      });

      // USFWS Critical Habitat
      (audit.biodiversity.critical_habitat_geojson || []).forEach(feat => {
        L.geoJSON(feat, {
          style: { color: "#dc2626", weight: 1.5, fillColor: "#ef4444", fillOpacity: 0.22 }
        }).bindPopup(`<strong>USFWS Critical Habitat</strong><br/>${feat.properties.species}`).addTo(critHabLayer);
      });

      // USGS PAD-US Protected Lands
      (audit.protected_areas.protected_geometries_geojson || []).forEach(feat => {
        L.geoJSON(feat, {
          style: { color: "#15803d", weight: 1.2, fillColor: "#22c55e", fillOpacity: 0.22 }
        }).bindPopup(`<strong>${feat.properties.name}</strong><br/>${feat.properties.manager} (${feat.properties.distance_km} km away)`).addTo(protectedLayer);
      });

      // Priority & Threatened Species points
      (audit.biodiversity.sample_observation_points || []).forEach(pt => {
        if (!pt.is_priority && !pt.is_threatened) return;
        L.circleMarker([pt.lat, pt.lon], {
          radius: pt.is_priority ? 5.5 : 4,
          color: pt.is_priority ? "#facc15" : "#38bdf8",
          weight: 1.5,
          fillColor: pt.is_priority ? "#eab308" : "#0ea5e9",
          fillOpacity: 0.85
        }).bindPopup(
          `<strong>${pt.common_name || pt.scientific_name}</strong><br/><em>${pt.scientific_name}</em><br/>Source: ${pt.source}`
        ).addTo(speciesLayer);
      });

      // Exact parcel/footprint polygon when available
      if (audit.site.geometry_geojson && audit.site.geometry_geojson.type !== "Point") {
        L.geoJSON(audit.site.geometry_geojson, {
          style: { color: "#ffffff", weight: 2.5, fillColor: color, fillOpacity: 0.35 }
        }).bindTooltip(`${audit.site.name} (Official Parcel Boundary)`).addTo(sitesLayer);
      }

      // Primary site marker
      const marker = L.circleMarker([audit.site.lat, audit.site.lon], {
        radius: 9,
        color: "#0f1720",
        weight: 2,
        fillColor: color,
        fillOpacity: 0.95
      }).addTo(sitesLayer);

      marker.bindTooltip(`${audit.site.name} — ${audit.score.total_score.toFixed(1)}/100 (${audit.score.risk_tier})`);
      marker.on("click", () => {
        renderDetail(audit);
        map.flyTo([audit.site.lat, audit.site.lon], 12, { duration: 0.5 });
      });
      markersById[audit.site.site_id] = marker;

      // Sidebar card
      const card = document.createElement("div");
      card.className = "site-card";
      card.dataset.siteId = audit.site.site_id;
      card.innerHTML = `
        <div class="site-card-top">
          <div class="site-name">${audit.site.name}</div>
          <span class="score-pill tier-${audit.score.risk_tier}">${audit.score.total_score.toFixed(1)}</span>
        </div>
        <div class="site-sub">
          ${audit.watershed.huc12_name || "Watershed"} · ${audit.watershed.wetland_acres_in_buffer.toFixed(0)} ac wetlands · ${audit.biodiversity.priority_species_matches.length} priority spp
        </div>
      `;
      card.addEventListener("click", () => {
        renderDetail(audit);
        map.flyTo([audit.site.lat, audit.site.lon], 12, { duration: 0.5 });
      });
      listEl.appendChild(card);

      if (idx === 0) {
        renderDetail(audit);
      }
    });
  </script>
</body>
</html>
"""
)


def build_static_atlas(
    audits: list[SiteAudit],
    config: AppConfig,
    output_dir: Path,
    footprint: CarbonFootprint | None = None,
) -> dict[str, Path]:
    """Export enriched GeoJSON, JSON bundle, footprint JSON, and static Leaflet HTML atlas."""
    output_dir.mkdir(parents=True, exist_ok=True)
    data_dir = output_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # 1. Open CC-BY-4.0 GeoJSON of audited sites
    features: list[dict[str, Any]] = []
    for audit in audits:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "site_id": audit.site.site_id,
                    "name": audit.site.name,
                    "site_type": audit.site.site_type,
                    "status": audit.site.status,
                    "operator": audit.site.operator,
                    "source": audit.site.source,
                    "reported_acres": audit.site.reported_acres,
                    "ecological_score": audit.score.total_score,
                    "risk_tier": audit.score.risk_tier,
                    "huc12": audit.watershed.huc12,
                    "huc12_name": audit.watershed.huc12_name,
                    "basin_name": audit.watershed.basin_name,
                    "wetland_acres_in_buffer": audit.watershed.wetland_acres_in_buffer,
                    "gbif_unique_species": audit.biodiversity.gbif_unique_species,
                    "inat_unique_species": audit.biodiversity.inat_unique_species,
                    "priority_species_count": len(audit.biodiversity.priority_species_matches),
                    "priority_species": [
                        m.common_name for m in audit.biodiversity.priority_species_matches
                    ],
                    "nearest_protected_area": audit.protected_areas.nearest_name,
                    "nearest_protected_km": audit.protected_areas.nearest_distance_km,
                    "echo_facility_count": audit.regulatory.echo_facility_count,
                    "egrid_subregion": audit.regulatory.egrid_subregion,
                    "egrid_co2_lb_per_mwh": audit.regulatory.egrid_co2_lb_per_mwh,
                },
                "geometry": audit.site.geometry_geojson,
            }
        )

    geojson_path = data_dir / "sites_enriched.geojson"
    geojson_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, indent=2),
        encoding="utf-8",
    )

    # 2. Full bundle JSON
    bundle = {
        "region": config.region.model_dump(),
        "footprint": footprint.model_dump() if footprint else None,
        "audits": [a.model_dump() for a in audits],
    }
    bundle_path = data_dir / "atlas_bundle.json"
    bundle_json = json.dumps(bundle, separators=(",", ":"))
    bundle_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    # 3. Footprint self-audit JSON
    footprint_path = output_dir / "footprint.json"
    if footprint is not None:
        footprint_path.write_text(footprint.model_dump_json(indent=2), encoding="utf-8")

    # 4. Self-contained static Leaflet HTML atlas
    html = ATLAS_HTML_TEMPLATE.render(config=config, bundle_json=bundle_json)
    index_path = output_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")

    return {
        "index_html": index_path,
        "sites_geojson": geojson_path,
        "atlas_bundle": bundle_path,
        "footprint_json": footprint_path,
    }
