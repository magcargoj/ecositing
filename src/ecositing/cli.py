"""Command-line interface for EcoSiting."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ecositing.ai.brief_generator import generate_public_comment_brief, write_hearing_packet
from ecositing.ai.permit_extractor import extract_permit_facts
from ecositing.cache import ResponseCache
from ecositing.config import load_config
from ecositing.ingest.nc_parcels import fetch_nc_parcel_site
from ecositing.ingest.sites import slugify
from ecositing.metrics.carbon import track_footprint
from ecositing.models import SiteRecord
from ecositing.pipeline import audit_single_site, run_region_audit
from ecositing.reports.brief_builder import write_site_briefs
from ecositing.web.atlas_builder import build_static_atlas

app = typer.Typer(
    name="ecositing",
    help="Open-source ecological & infrastructure impact atlas for public-interest siting accountability.",
    add_completion=False,
)
console = Console()


def _print_summary_table(audits, footprint) -> None:
    table = Table(title="EcoSiting Ecological Sensitivity Summary")
    table.add_column("Site", style="bold")
    table.add_column("Score", justify="right")
    table.add_column("Tier")
    table.add_column("Watershed (HUC-12)")
    table.add_column("Wetlands (ac)", justify="right")
    table.add_column("Priority Spp", justify="right")
    table.add_column("Nearest Preserve")

    for a in audits:
        tier_style = {
            "Critical": "bold red",
            "High": "bold yellow",
            "Moderate": "cyan",
            "Low": "green",
        }.get(a.score.risk_tier, "white")
        nearest = (
            f"{a.protected_areas.nearest_name} ({a.protected_areas.nearest_distance_km:.1f} km)"
            if a.protected_areas.nearest_name and a.protected_areas.nearest_distance_km is not None
            else "> 5 km"
        )
        table.add_row(
            a.site.name,
            f"{a.score.total_score:.1f}/100",
            f"[{tier_style}]{a.score.risk_tier}[/{tier_style}]",
            a.watershed.huc12_name or "Unknown",
            f"{a.watershed.wetland_acres_in_buffer:,.1f}",
            str(len(a.biodiversity.priority_species_matches)),
            nearest,
        )

    console.print(table)
    console.print(
        f"[green]Self-Audited Compute Footprint:[/green] "
        f"{footprint.energy_wh:.4f} Wh | {footprint.co2_grams:.4f} g CO2e | "
        f"{footprint.water_ml:.3f} mL H2O ({footprint.duration_seconds}s, {footprint.tracker_mode})"
    )


@app.command("run")
def run_region(
    config_path: Path = typer.Option(
        Path("configs/brunswick_nc.yaml"),
        "--config",
        "-c",
        help="Path to region YAML configuration file.",
    ),
    output_dir: Path = typer.Option(
        Path("dist"),
        "--output",
        "-o",
        help="Directory for generated static atlas, GeoJSONs, and Markdown dossiers.",
    ),
    no_cache: bool = typer.Option(
        False,
        "--no-cache",
        help="Bypass cached API responses and query live public endpoints fresh.",
    ),
) -> None:
    """Run full ecological & regulatory audit for a configured region and build the static web atlas."""
    config, repo_root = load_config(config_path)
    ttl_days = 0 if no_cache else config.sources.cache_ttl_days
    cache = ResponseCache(repo_root / "data" / "cache.sqlite", ttl_days=ttl_days)
    out = output_dir if output_dir.is_absolute() else (repo_root / output_dir)

    console.print(f"[bold cyan]EcoSiting[/bold cyan] — Auditing region: [bold]{config.region.name}[/bold]")

    with track_footprint(
        egrid_subregion=config.region.egrid_subregion,
        grid_water_liters_per_kwh=config.region.grid_water_liters_per_kwh,
    ) as footprint:
        def _progress(idx: int, total: int, name: str) -> None:
            console.print(f"  [{idx}/{total}] Auditing [bold]{name}[/bold]...")

        audits, warnings = run_region_audit(
            config=config,
            repo_root=repo_root,
            cache=cache,
            progress_cb=_progress,
        )

    # Write outputs with finalized footprint metrics
    brief_paths = write_site_briefs(audits, config, out, footprint=footprint)
    atlas_paths = build_static_atlas(audits, config, out, footprint=footprint)

    _print_summary_table(audits, footprint)
    if warnings:
        console.print(f"[yellow]API Warnings ({len(warnings)}):[/yellow] " + "; ".join(warnings[:3]))
    console.print(f"[bold green]Static Atlas built:[/bold green] {atlas_paths['index_html']}")
    console.print(f"[bold green]Site Briefs written:[/bold green] {len(brief_paths)} dossiers in {out / 'briefs'}")


@app.command("audit-point")
def audit_point(
    lat: float = typer.Option(..., "--lat", help="Latitude in decimal degrees (e.g., 34.105)."),
    lon: float = typer.Option(..., "--lon", help="Longitude in decimal degrees (e.g., -78.285)."),
    name: str = typer.Option(..., "--name", help="Descriptive name for the proposed site or parcel."),
    site_type: str = typer.Option(
        "proposed_datacenter",
        "--site-type",
        help="Site type (e.g., proposed_datacenter, industrial_megasite, custom_audit).",
    ),
    acres: float | None = typer.Option(None, "--acres", help="Optional reported parcel acreage."),
    config_path: Path = typer.Option(
        Path("configs/brunswick_nc.yaml"),
        "--config",
        "-c",
        help="Path to region YAML configuration file.",
    ),
    output_dir: Path = typer.Option(
        Path("dist"),
        "--output",
        "-o",
        help="Output directory for the generated brief and updated atlas.",
    ),
) -> None:
    """Audit any custom coordinate (e.g., a newly proposed data center or rezoning parcel) in seconds."""
    config, repo_root = load_config(config_path)
    cache = ResponseCache(repo_root / "data" / "cache.sqlite", ttl_days=config.sources.cache_ttl_days)
    out = output_dir if output_dir.is_absolute() else (repo_root / output_dir)

    custom_site = SiteRecord(
        site_id=slugify(name),
        name=name,
        site_type=site_type,
        status="proposed",
        operator="Community-Submitted Audit",
        source="cli_audit_point",
        lat=round(lat, 6),
        lon=round(lon, 6),
        reported_acres=acres,
        geometry_geojson={"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
        notes="Ad-hoc parcel audit generated via ecositing audit-point.",
    )

    console.print(f"[bold cyan]EcoSiting[/bold cyan] — Auditing custom parcel: [bold]{name}[/bold] ({lat}, {lon})")

    with track_footprint(
        egrid_subregion=config.region.egrid_subregion,
        grid_water_liters_per_kwh=config.region.grid_water_liters_per_kwh,
    ) as footprint:
        audit = audit_single_site(custom_site, config, cache)

    brief_paths = write_site_briefs([audit], config, out, footprint=footprint)
    _print_summary_table([audit], footprint)
    console.print(f"[bold green]Ecological Dossier written:[/bold green] {brief_paths[0]}")


@app.command("audit-parcel")
def audit_parcel(
    parcel: list[str] = typer.Option(
        ...,
        "--parcel",
        "-p",
        help="Official NC county tax parcel ID (repeatable, e.g., -p 22700001 -p 2270000901).",
    ),
    name: str = typer.Option(..., "--name", help="Descriptive name for the proposed project."),
    county: str = typer.Option("Brunswick", "--county", help="North Carolina county name."),
    site_type: str = typer.Option(
        "proposed_planned_development",
        "--site-type",
        help="Site type (e.g., proposed_datacenter, proposed_planned_development, industrial_megasite).",
    ),
    config_path: Path = typer.Option(
        Path("configs/brunswick_nc.yaml"),
        "--config",
        "-c",
        help="Path to region YAML configuration file.",
    ),
    output_dir: Path = typer.Option(
        Path("dist"),
        "--output",
        "-o",
        help="Output directory for the generated brief.",
    ),
) -> None:
    """Pull exact official parcel boundary from NC OneMap and run a full ecological audit."""
    config, repo_root = load_config(config_path)
    cache = ResponseCache(repo_root / "data" / "cache.sqlite", ttl_days=config.sources.cache_ttl_days)
    out = output_dir if output_dir.is_absolute() else (repo_root / output_dir)

    console.print(
        f"[bold cyan]EcoSiting[/bold cyan] — Fetching NC OneMap parcel(s) [bold]{', '.join(parcel)}[/bold] in {county} County..."
    )

    with track_footprint(
        egrid_subregion=config.region.egrid_subregion,
        grid_water_liters_per_kwh=config.region.grid_water_liters_per_kwh,
    ) as footprint:
        site_record = fetch_nc_parcel_site(
            county=county,
            parcel_ids=parcel,
            name=name,
            site_type=site_type,
            cache=cache,
        )
        audit = audit_single_site(site_record, config, cache)

    brief_paths = write_site_briefs([audit], config, out, footprint=footprint)
    _print_summary_table([audit], footprint)
    console.print(f"[bold green]Ecological Dossier written:[/bold green] {brief_paths[0]}")


@app.command("inspect-permit")
def inspect_permit(
    document_path: Path = typer.Argument(
        ...,
        help="Path to a county zoning PDF, Planned Development packet, or NC DEQ public notice (.pdf/.txt/.md).",
    ),
    case: str | None = typer.Option(
        None,
        "--case",
        help="Optional case/docket ID (e.g., SS-293, PD-184, Z-947CZ) to isolate a single item in a multi-case agenda PDF.",
    ),
    recipient: str = typer.Option(
        "Brunswick County Board of Commissioners & Planning Board",
        "--recipient",
        "-r",
        help="Target board or agency receiving the public comment.",
    ),
    county: str = typer.Option(
        "Brunswick",
        "--county",
        help="NC county name for automatic NC OneMap parcel polygon lookup if parcel IDs appear in the filing.",
    ),
    parcel: list[str] = typer.Option(
        [],
        "--parcel",
        "-p",
        help="Optional explicit NC parcel ID(s) to audit alongside the permit filing.",
    ),
    lat: float | None = typer.Option(None, "--lat", help="Optional fallback latitude if no parcel ID exists."),
    lon: float | None = typer.Option(None, "--lon", help="Optional fallback longitude if no parcel ID exists."),
    model: str | None = typer.Option(
        None,
        "--model",
        "-m",
        help="Override local Ollama model name (default from region YAML, e.g., qwen2.5:7b).",
    ),
    skip_ecology: bool = typer.Option(
        False,
        "--skip-ecology",
        help="Only extract permit facts and draft comment without running live federal GIS lookups.",
    ),
    config_path: Path = typer.Option(
        Path("configs/brunswick_nc.yaml"),
        "--config",
        "-c",
        help="Path to region YAML configuration file.",
    ),
    output_dir: Path = typer.Option(
        Path("dist"),
        "--output",
        "-o",
        help="Output directory for the generated hearing packet and extracted JSON.",
    ),
) -> None:
    """Parse a permit/zoning PDF locally via Ollama and generate a cited Public Comment & 2-Minute Hearing Script."""
    config, repo_root = load_config(config_path)
    ai_cfg = config.ai.model_copy()
    if model:
        ai_cfg.model = model

    cache = ResponseCache(repo_root / "data" / "cache.sqlite", ttl_days=config.sources.cache_ttl_days)
    out = output_dir if output_dir.is_absolute() else (repo_root / output_dir)

    console.print(
        f"[bold cyan]EcoSiting Phase 2[/bold cyan] — Inspecting [bold]{document_path.name}[/bold] "
        f"locally via [green]{ai_cfg.provider}/{ai_cfg.model}[/green] (zero cloud AI)..."
    )

    with track_footprint(
        egrid_subregion=config.region.egrid_subregion,
        grid_water_liters_per_kwh=config.region.grid_water_liters_per_kwh,
    ) as footprint:
        extraction = extract_permit_facts(document_path, ai_cfg, case_query=case)
        console.print(
            f"  ✓ Extracted [bold]{extraction.project_name}[/bold] "
            f"(analyzed {len(extraction.pages_analyzed)}/{extraction.total_pages} high-signal pages; "
            f"parcels: {', '.join(extraction.parcel_ids) or 'none detected'})"
        )

        audit = None
        if not skip_ecology:
            target_parcels = list(parcel) or extraction.parcel_ids
            if target_parcels:
                try:
                    console.print(
                        f"  ✓ Auto-fetching official NC OneMap boundary for parcel(s) {', '.join(target_parcels)}..."
                    )
                    site_record = fetch_nc_parcel_site(
                        county=extraction.county or county,
                        parcel_ids=target_parcels,
                        name=extraction.project_name,
                        site_type="proposed_planned_development",
                        cache=cache,
                    )
                    audit = audit_single_site(site_record, config, cache)
                except Exception as exc:
                    console.print(f"  [yellow]Parcel auto-lookup skipped:[/yellow] {exc}")
            elif lat is not None and lon is not None:
                site_record = SiteRecord(
                    site_id=slugify(extraction.project_name),
                    name=extraction.project_name,
                    site_type="proposed_datacenter",
                    status="proposed",
                    operator=extraction.applicant or "Unknown",
                    source="permit_pdf",
                    lat=round(lat, 6),
                    lon=round(lon, 6),
                    geometry_geojson={"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                )
                audit = audit_single_site(site_record, config, cache)

        console.print("  ✓ Synthesizing cited Written Public Comment & 2-Minute Spoken Script locally...")
        brief = generate_public_comment_brief(
            extraction=extraction,
            recipient_body=recipient,
            ai_config=ai_cfg,
            audit=audit,
        )

    slug = slugify(extraction.project_name or document_path.stem)
    written = write_hearing_packet(
        extraction=extraction,
        brief=brief,
        output_dir=out,
        slug=slug,
        audit=audit,
        footprint=footprint,
    )

    if audit is not None:
        _print_summary_table([audit], footprint)
    else:
        console.print(
            f"[green]Self-Audited Local AI Footprint:[/green] "
            f"{footprint.energy_wh:.4f} Wh | {footprint.co2_grams:.4f} g CO2e | "
            f"{footprint.water_ml:.3f} mL H2O ({footprint.duration_seconds}s, {footprint.tracker_mode})"
        )

    console.print(f"[bold green]Public Hearing Packet written:[/bold green] {written['hearing_packet_md']}")
    console.print(f"[bold green]Structured Permit JSON written:[/bold green] {written['extracted_json']}")


if __name__ == "__main__":
    app()
