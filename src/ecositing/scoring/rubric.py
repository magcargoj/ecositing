"""Deterministic, transparent 4-pillar Environmental Science scoring rubric."""

from __future__ import annotations

from ecositing.models import (
    BiodiversityMetrics,
    EcologicalScore,
    PillarScore,
    ProtectedAreaMetrics,
    RegulatoryMetrics,
    ScoringWeights,
    SiteRecord,
    WatershedMetrics,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, val)), 1)


def score_site_audit(
    site: SiteRecord,
    watershed: WatershedMetrics,
    biodiversity: BiodiversityMetrics,
    protected_areas: ProtectedAreaMetrics,
    regulatory: RegulatoryMetrics,
    weights: ScoringWeights | None = None,
) -> EcologicalScore:
    """Compute an auditable 0-100 Ecological Sensitivity & Stress Index."""
    w = weights or ScoringWeights()

    # ------------------------------------------------------------------
    # Pillar 1: Hydrology & Wetlands
    # ------------------------------------------------------------------
    hydro_raw = 0.0
    hydro_rationale: list[str] = []

    wetland_acres = watershed.wetland_acres_in_buffer
    if wetland_acres > 0:
        # Up to 18/30 pts based on wetland acreage inside the ecological buffer
        acres_pts = min(18.0, (wetland_acres / 500.0) * 18.0)
        hydro_raw += acres_pts
        hydro_rationale.append(
            f"{wetland_acres:,.1f} acres of USFWS NWI wetlands mapped across {watershed.wetland_count} polygons inside the buffer."
        )
    else:
        hydro_rationale.append("No NWI wetland polygons mapped inside the buffer envelope (field delineation still recommended).")

    # Extra sensitivity for forested/shrub pocosins and estuarine marshes (high peat carbon & post-Sackett vulnerability)
    pocosin_or_estuarine = sum(
        acres
        for wtype, acres in watershed.wetland_by_type.items()
        if any(tok in wtype.lower() for tok in ("forested", "shrub", "estuarine", "emergent"))
    )
    if pocosin_or_estuarine >= 50.0:
        hydro_raw += 6.0
        hydro_rationale.append(
            f"{pocosin_or_estuarine:,.1f} acres of high-value forested/shrub (pocosin) or estuarine wetlands face heightened carbon-loss and post-Sackett vulnerability."
        )
    elif pocosin_or_estuarine > 0:
        hydro_raw += 3.0
        hydro_rationale.append(
            f"{pocosin_or_estuarine:,.1f} acres of forested/shrub or estuarine wetlands detected within the buffer."
        )

    if watershed.downstream_length_km > 0:
        hydro_raw += 4.0
        basin_label = watershed.basin_name or watershed.huc12_name or "downstream waterways"
        hydro_rationale.append(
            f"Hydrologically linked to {watershed.downstream_length_km:.1f} km of mapped downstream flowlines in {basin_label}."
        )
    if watershed.huc8 in {"03030005", "03040206", "03040208"}:
        hydro_raw += 2.0
        hydro_rationale.append(
            f"Drains into coastal-plain priority basin {watershed.basin_name} (HUC-8 {watershed.huc8})."
        )

    hydro_score = _clamp((hydro_raw / 30.0) * w.hydrology_wetlands, 0.0, w.hydrology_wetlands)

    # ------------------------------------------------------------------
    # Pillar 2: Biodiversity & Endemic Species
    # ------------------------------------------------------------------
    bio_raw = 0.0
    bio_rationale: list[str] = []

    if biodiversity.critical_habitat_species:
        bio_raw += 12.0
        bio_rationale.append(
            f"Overlaps USFWS federally designated Critical Habitat ({biodiversity.critical_habitat_overlap_acres:,.1f} ac) for: {', '.join(biodiversity.critical_habitat_species)}."
        )

    prio_count = len(biodiversity.priority_species_matches)
    if prio_count > 0:
        prio_pts = min(14.0, prio_count * 4.5)
        bio_raw += prio_pts
        matched_names = ", ".join(
            f"{m.common_name} ({m.observation_count})" for m in biodiversity.priority_species_matches[:5]
        )
        bio_rationale.append(
            f"{prio_count} regional Priority/Endemic species documented inside buffer: {matched_names}."
        )
    else:
        bio_rationale.append(
            "No Priority Watchlist species yet documented in public GBIF/iNaturalist records inside this buffer (may reflect under-surveying)."
        )

    total_species = max(biodiversity.gbif_unique_species, biodiversity.inat_unique_species)
    if total_species > 0:
        richness_pts = min(6.0, (total_species / 200.0) * 6.0)
        bio_raw += richness_pts
        bio_rationale.append(
            f"Public biodiversity records document {biodiversity.gbif_unique_species} GBIF species ({biodiversity.gbif_total_occurrences:,} occurrences) and {biodiversity.inat_unique_species} iNaturalist species ({biodiversity.inat_total_observations:,} observations)."
        )

    threatened_total = biodiversity.gbif_iucn_threatened_count + biodiversity.inat_threatened_count
    if threatened_total > 0:
        bio_raw += min(4.0, threatened_total * 1.0)
        bio_rationale.append(
            f"{threatened_total} IUCN/iNaturalist threatened-taxon records flagged in the buffer."
        )

    bio_score = _clamp((bio_raw / 30.0) * w.biodiversity_endemics, 0.0, w.biodiversity_endemics)

    # ------------------------------------------------------------------
    # Pillar 3: Protected Lands & Habitat Connectivity
    # ------------------------------------------------------------------
    prot_raw = 0.0
    prot_rationale: list[str] = []

    nearest_km = protected_areas.nearest_distance_km
    if nearest_km is not None:
        if nearest_km <= 0.5:
            prot_raw += 14.0
        elif nearest_km <= 2.0:
            prot_raw += 10.5
        elif nearest_km <= 4.0:
            prot_raw += 6.5
        else:
            prot_raw += 3.5
        prot_rationale.append(
            f"Nearest USGS PAD-US protected area is {protected_areas.nearest_name} ({nearest_km:.2f} km away)."
        )
    else:
        prot_rationale.append("No USGS PAD-US protected areas mapped within the 5 km proximity search envelope.")

    num_areas = len(protected_areas.areas_within_proximity)
    if num_areas >= 3:
        prot_raw += 3.5
        prot_rationale.append(f"{num_areas} distinct protected lands/easements lie within 5 km, indicating an active conservation corridor.")
    elif num_areas >= 1:
        prot_raw += 1.5

    if site.reported_acres is not None:
        if site.reported_acres >= 500:
            prot_raw += 2.5
            prot_rationale.append(f"Large reported land footprint ({site.reported_acres:,.0f} acres) increases habitat fragmentation & impervious runoff risk.")
        elif site.reported_acres >= 100:
            prot_raw += 1.5
            prot_rationale.append(f"Substantial reported land footprint ({site.reported_acres:,.0f} acres).")

    prot_score = _clamp((prot_raw / 20.0) * w.protected_lands, 0.0, w.protected_lands)

    # ------------------------------------------------------------------
    # Pillar 4: Air, Permits & Grid Carbon Context
    # ------------------------------------------------------------------
    reg_raw = 0.0
    reg_rationale: list[str] = []

    # Scale grid carbon intensity (0-10 pts; 1200 lb CO2/MWh -> 10 pts)
    grid_pts = min(10.0, (regulatory.egrid_co2_lb_per_mwh / 1200.0) * 10.0)
    reg_raw += grid_pts
    reg_rationale.append(
        f"EPA eGRID subregion {regulatory.egrid_subregion} ({regulatory.egrid_subregion_name}) averages {regulatory.egrid_co2_lb_per_mwh:.0f} lb CO2/MWh ({regulatory.egrid_fossil_pct:.0f}% fossil / {regulatory.egrid_clean_pct:.0f}% clean)."
    )

    if regulatory.echo_facility_count > 0:
        fac_pts = min(6.0, (regulatory.echo_facility_count / 15.0) * 6.0)
        reg_raw += fac_pts
        reg_rationale.append(
            f"{regulatory.echo_facility_count} EPA ECHO regulated facilities within 5 km ({regulatory.cwa_facility_count} Clean Water, {regulatory.caa_facility_count} Clean Air)."
        )
    else:
        reg_rationale.append("Low existing EPA ECHO industrial permit density within 5 km (greenfield industrialization risk).")

    if regulatory.noncompliant_count > 0:
        reg_raw += min(4.0, regulatory.noncompliant_count * 1.5)
        reg_rationale.append(
            f"{regulatory.noncompliant_count} nearby EPA ECHO facilities show recent compliance violation quarters."
        )
    else:
        # Account for undisclosed cooling/backup diesel risk on new/proposed sites
        reg_raw += 2.0
        reg_rationale.append(
            "Facility-specific cooling water volume and emergency diesel generator NOx/PM2.5 emissions are not yet publicly disclosed."
        )

    reg_score = _clamp((reg_raw / 20.0) * w.air_permits_grid, 0.0, w.air_permits_grid)

    total_score = _clamp(hydro_score + bio_score + prot_score + reg_score, 0.0, 100.0)
    if total_score >= 75:
        risk_tier = "Critical"
    elif total_score >= 55:
        risk_tier = "High"
    elif total_score >= 35:
        risk_tier = "Moderate"
    else:
        risk_tier = "Low"

    pillars = [
        PillarScore(
            key="hydrology_wetlands",
            label="Hydrology & Wetlands",
            score=hydro_score,
            max_score=w.hydrology_wetlands,
            rationale=hydro_rationale,
        ),
        PillarScore(
            key="biodiversity_endemics",
            label="Biodiversity & Endemic Species",
            score=bio_score,
            max_score=w.biodiversity_endemics,
            rationale=bio_rationale,
        ),
        PillarScore(
            key="protected_lands",
            label="Protected Lands & Corridors",
            score=prot_score,
            max_score=w.protected_lands,
            rationale=prot_rationale,
        ),
        PillarScore(
            key="air_permits_grid",
            label="Air, Permits & Grid Carbon",
            score=reg_score,
            max_score=w.air_permits_grid,
            rationale=reg_rationale,
        ),
    ]

    # ------------------------------------------------------------------
    # Key Findings, Data Gaps (Hearing Questions), and Mitigation Levers
    # ------------------------------------------------------------------
    key_findings: list[str] = []
    if watershed.huc12_name:
        key_findings.append(
            f"Located in HUC-12 subwatershed '{watershed.huc12_name}' ({watershed.huc12}), draining to {watershed.basin_name or 'coastal waters'}."
        )
    if wetland_acres > 0:
        key_findings.append(
            f"{wetland_acres:,.1f} acres of mapped USFWS NWI wetlands sit within the {3.0:.0f} km ecological zone."
        )
    if biodiversity.priority_species_matches:
        sp_list = ", ".join(m.common_name for m in biodiversity.priority_species_matches[:4])
        key_findings.append(f"Priority/Endemic species confirmed nearby: {sp_list}.")
    if protected_areas.nearest_name and protected_areas.nearest_distance_km is not None:
        key_findings.append(
            f"{protected_areas.nearest_distance_km:.2f} km from {protected_areas.nearest_name}."
        )

    is_industrial_or_dc = any(
        tok in (site.site_type or "").lower()
        for tok in ("datacenter", "data_center", "industrial", "utility")
    )

    if is_industrial_or_dc:
        data_gaps = [
            "Cooling architecture & peak daily water demand (MGD) not disclosed — ask whether closed-loop/air cooling will be required instead of evaporative potable water cooling.",
            "Backup diesel generator bank size (MW) and permitted annual NOx/PM2.5/noise (dBA) limits not yet linked from NC DEQ air permit filings.",
            "On-site seasonal wetland & rare-plant biological survey needed (post-Sackett isolated pocosins and ephemeral amphibian wetlands may be omitted from federal jurisdiction).",
            "Stormwater thermal discharge and downstream blackwater runoff controls should be verified prior to site clearing.",
        ]
        mitigation_levers = [
            "Require closed-loop or air-cooled heat rejection (eliminating 80–95% of evaporative freshwater consumption) or reclaimed non-potable water.",
            "Prioritize already-disturbed industrial/brownfield parcels over intact longleaf pine savannas, pocosins, or wildlife corridors — avoid wetland filling rather than relying solely on off-site mitigation credits.",
            "Mandate >=100–300 ft native vegetated riparian buffers, dark-sky outdoor lighting, and acoustic baffling (<55 dBA at property line) to protect nocturnal wildlife and avian breeding.",
            "Require verifiable additionality for 24/7 carbon-free electricity procurement (Duke Energy Clean Energy programs / new solar + storage) and Tier 4 Final or battery-hybrid backup power instead of high-emission diesel generators.",
            "Establish a pre-construction baseline biodiversity survey (iNaturalist BioBlitz + BirdNET acoustic monitoring) with public annual reporting.",
        ]
    else:
        data_gaps = [
            "Exact Clean Water Act Section 404/401 wetland fill acreage AND isolated non-jurisdictional pocosin/ephemeral wetland impacts (post-Sackett) should be disclosed prior to approval.",
            "Post-development impervious surface runoff, 100-year/500-year flood-fringe drainage capacity, and downstream coastal water quality modeling should be published for public review.",
            "On-site seasonal biological survey for rare coastal-plain flora and fauna (longleaf savanna species, amphibians, nesting birds) is needed before clearing.",
            "Permanent conservation corridor setbacks and hydrologic buffering adjacent to neighboring land-trust easements or protected areas should be explicitly conditioned.",
        ]
        mitigation_levers = [
            "Require full avoidance of mapped wetlands and isolated pocosins rather than filling wetlands and relying on off-site mitigation credits.",
            "Mandate >=100–300 ft native vegetated riparian buffers and permanent wildlife corridor connectivity to neighboring protected lands and land-trust easements.",
            "Require low-impact development (LID) stormwater controls (permeable surfaces, native bioswales, zero net increase in peak stormwater runoff) to protect downstream rivers and estuaries.",
            "Require dark-sky outdoor lighting and native coastal-plain landscaping (longleaf pine / native pollinator flora) instead of turfgrass and invasive ornamentals.",
            "Establish a pre-construction baseline biodiversity survey (iNaturalist BioBlitz + acoustic monitoring) with public reporting.",
        ]

    return EcologicalScore(
        total_score=total_score,
        risk_tier=risk_tier,
        pillars=pillars,
        key_findings=key_findings,
        data_gaps=data_gaps,
        mitigation_levers=mitigation_levers,
    )
