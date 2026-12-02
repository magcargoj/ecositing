# EcoSiting — Open-Source Ecological & Infrastructure Impact Atlas

[![CI Tests](https://github.com/magcargoj/ecositing/actions/workflows/ci.yml/badge.svg)](https://github.com/magcargoj/ecositing/actions/workflows/ci.yml)
[![Publish Public Atlas](https://github.com/magcargoj/ecositing/actions/workflows/publish-atlas.yml/badge.svg)](https://github.com/magcargoj/ecositing/actions/workflows/publish-atlas.yml)

**Turning open environmental science and frugal AI back onto data center and rapid development siting—for the public good.**

👉 **Live Brunswick County, NC Public Atlas:** `https://magcargoj.github.io/ecositing/` *(auto-refreshed weekly via GitHub Actions with zero ongoing server energy)*

EcoSiting is a 100% free, open-source Python + static-web GIS platform that audits existing and proposed data centers, industrial megasites, and major development parcels against authoritative federal and global biodiversity, wetland, watershed, protected-land, and regulatory permit datasets.

Started locally in **Brunswick County, NC** (home to the Green Swamp Preserve, the native epicenter of the Venus flytrap, longleaf pine savannas, pocosin wetlands, and the Lower Cape Fear, Waccamaw, and Shallotte watersheds), and designed as a **config-driven template** so any community in the U.S. can fork it for their own county in 5 minutes (see [CONTRIBUTING.md](CONTRIBUTING.md)).

## Quick Start

```bash
# 1. Create virtual environment (Python 3.11+)
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 2. Run the Brunswick County ecological audit & build the static atlas
ecositing run --config configs/brunswick_nc.yaml

# 3. View the interactive public atlas locally
python -m http.server -d dist 8000
# Open http://localhost:8000
```

## Audit Any Proposed Parcel (2 Ways)

### 1. By Official NC County Tax Parcel ID (Pulls Exact Boundary from NC OneMap)
```bash
ecositing audit-parcel \
  --county Brunswick \
  --parcel 22700001 --parcel 2270000901 \
  --name "PD-184 Sunset Beach Tract" \
  --config configs/brunswick_nc.yaml
```

### 2. By Any Latitude / Longitude Coordinate (Anywhere in the U.S.)
```bash
ecositing audit-point \
  --lat 34.105 \
  --lon -78.285 \
  --name "Proposed Site Near Green Swamp" \
  --site-type proposed_datacenter \
  --config configs/brunswick_nc.yaml
```

## Phase 2: Local-First AI Permit Watchdog (Zero Cloud AI via Ollama)

Parse county zoning packets, Planned Development filings, or NC DEQ public notices **100% locally on your own computer** (zero cloud data center water/carbon) and automatically generate a citation-backed **Written Public Comment Letter** and **2-Minute Spoken Hearing Script**:

```bash
# 1. Install Ollama locally and pull a fast open model
brew install ollama
brew services start ollama
ollama pull qwen2.5:7b

# 2. Install optional AI extras
pip install -e ".[dev,ai]"

# 3. Inspect any zoning/permit PDF (auto-fetches NC OneMap parcel polygon + federal ecology!)
ecositing inspect-permit examples/sample_brunswick_pd184_notice.txt --config configs/brunswick_nc.yaml
```

Generated packets are saved to `dist/permits/<project>_hearing_packet.md` with exact `[Page N]` citations and CodeCarbon energy/CO₂e/water self-auditing.

## Built-In GitHub Automation
- **Automated Testing (`.github/workflows/ci.yml`)**: Runs the full `pytest` suite on every push and pull request.
- **Weekly Automated Atlas Refresh & GitHub Pages Deploy (`.github/workflows/publish-atlas.yml`)**: Refreshes ecological/regulatory data every Monday morning (and on push to `main` or manual trigger) and deploys the static interactive Leaflet atlas + Markdown dossiers to GitHub Pages for free.
- **Community Site Submissions (`.github/ISSUE_TEMPLATE/submit-site.yml`)**: Anyone can submit a newly proposed rezoning, data center, or parcel ID via GitHub Issues.

## Authoritative Public Data Sources (100% Free, Zero API Keys)
- **NC OneMap Parcels** — Official North Carolina county tax parcel polygon boundaries
- **OpenStreetMap Overpass API** — Mapped data centers (`telecom=data_center`, `building=data_centre`)
- **USGS WBD & NLDI** — HUC-12 watersheds & downstream river flowline tracing
- **USFWS National Wetlands Inventory (NWI)** — Pocosin, forested, emergent & estuarine wetlands
- **USFWS Critical Habitat** — Federally designated Threatened & Endangered species habitats
- **GBIF & iNaturalist** — Documented species richness, IUCN Red List & regional Priority Species Watchlist
- **USGS PAD-US** — Protected lands, preserves, land-trust easements & Safe Harbor habitats
- **EPA ECHO & eGRID** — Clean Air / Clean Water regulated facilities & regional grid carbon intensity

## Carbon & Water Transparency + Open Licenses
- **Self-Audited Compute Footprint**: Every run measures its own compute via CodeCarbon + regional water intensity and publishes exact `Wh`, `g CO2e`, and `mL H2O` to `dist/footprint.json` and the atlas footer. Read our honest build & net-positive accounting in [FOOTPRINT_LEDGER.md](FOOTPRINT_LEDGER.md).
- **Code License**: GNU AGPL-3.0-or-later ([LICENSE](LICENSE))
- **Generated Data & Briefs License**: CC-BY-4.0 ([DATA_LICENSE.md](DATA_LICENSE.md))
