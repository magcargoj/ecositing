# Contributing & Adapting EcoSiting for Your Own County

EcoSiting was started in **Brunswick County, NC**, but it is built as a free, open-source public template (`AGPL-3.0` code / `CC-BY-4.0` data) so **any community, watershed group, or citizen scientist in the United States** can launch their own ecological watchdog atlas at zero server cost.

## Launch an Atlas for Your Own County in 5 Minutes

1. **Fork this repository** on GitHub.
2. **Create your region config**:
   Copy `configs/brunswick_nc.yaml` to `configs/<your_county>.yaml` and update:
   - `region.name`, `region.bbox` (`[min_lon, min_lat, max_lon, max_lat]`), and `region.center`
   - `region.egrid_subregion` (find yours in `src/ecositing/ecology/grid_context.py`)
   - `priority_species` (add your local threatened, endangered, or endemic species!)
3. **Add known or proposed sites**:
   Create `data/<your_county>_sites.geojson` (and point `sources.custom_sites_file` to it), or rely on live OpenStreetMap data center discovery (`sources.osm_overpass: true`).
4. **Update the GitHub Pages workflow**:
   In `.github/workflows/publish-atlas.yml`, point `--config` to `configs/<your_county>.yaml`.
5. **Enable GitHub Pages** (`Settings → Pages → Source: GitHub Actions`). Your interactive atlas will auto-publish and refresh every Monday morning for free!

## Running Tests Locally

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v tests/
```

## Ways to Help (No Coding Required!)
- **Submit proposed sites**: Open a **Site Submission** issue with a county Planning Board notice or parcel ID.
- **Add iNaturalist observations**: Document rare flora/fauna along public trails and corridors near developing areas—EcoSiting pulls live iNaturalist & GBIF data automatically.
- **Share ecological dossiers**: Download Markdown dossiers from the live atlas and share them with local land trusts, riverkeepers, and county commissioners ahead of public hearings.
