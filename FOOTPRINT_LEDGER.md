# Carbon & Water Footprint Ledger (Honest Net-Positive Accounting)

This project exists to reduce ecological harm from data centers and rapid land
development. To walk the talk honestly—without relying on questionable commercial
carbon offsets—we account for **both** the compute/AI footprint of building and
running this tool **and** the real ecological leverage required to be net positive.

---

## 1. Transparent Footprint Estimate: Planning & Building Phase 1

Cloud LLM inference and local software development consume real electricity and
cooling water. Using published peer-reviewed & industry estimates for frontier AI
inference (~0.3–3 Wh and ~0.5–5 mL evaporative + power-plant water per complex
reasoning turn, plus local Apple Silicon laptop power of ~15–25 W during coding
and test execution):

| Activity | Estimated Energy | Estimated $\text{CO}_2\text{e}$ | Estimated Water ($\text{H}_2\text{O}$) | Basis / Notes |
| :--- | :---: | :---: | :---: | :--- |
| Cloud AI planning, research & Phase 1 code generation (~15–25 rich turns) | 40 – 120 Wh | 16 – 50 g | 80 – 450 mL | Conservative upper bound including data center PUE (~1.1–1.3) & cooling + grid thermal water |
| Local Apple Silicon Mac build, tests & live Brunswick County audit | 10 – 25 Wh | 3 – 8 g | 20 – 60 mL | Measured directly by CodeCarbon in `dist/footprint.json` + NC `SRVC` water intensity (~2.1 L/kWh) |
| **Total Phase 1 Creation Footprint (Conservative Upper Bound)** | **~150 Wh** | **~60 g $\text{CO}_2\text{e}$** | **~510 mL (~0.5 L)** | Roughly equal to driving 0.15 miles in a gas car or flushing a toilet ~1/10th of a time |

> **Runtime Footprint Going Forward:** Every time `ecositing run` executes,
> **CodeCarbon** measures the actual local energy (Wh), $\text{CO}_2\text{e}$ (grams),
> and estimated indirect grid water consumption (mL, using the regional eGRID
> thermoelectric water consumption factor) and publishes it in `dist/footprint.json`
> and on the interactive Web Atlas footer. SQLite caching prevents redundant API calls,
> and static GitHub Pages hosting keeps ongoing server energy near zero.

---

## 2. How We Achieve Genuine Net-Positive Impact (Not Greenwashing)

Buying cheap commercial carbon credits rarely guarantees real ecological additionality.
Instead, we pursue **three concrete, high-integrity levers**—ordered from smallest to
largest impact:

### Lever A: Minimize Future AI Footprint at the Source (Phase 2 Local AI)
- Run Phase 2 permit PDF parsing locally on **Apple Silicon via Ollama** (zero cloud
  hyperscale data-center water consumption; draws ~15–25 W locally only during active runs).
- Keep 90%+ of analysis deterministic (Shapely + public federal GIS APIs) instead of
  calling LLMs for tasks code already solves accurately.

### Lever B: Direct, Tangible Local Ecological Action (Brunswick County, NC)
To directly outweigh the ~60 g $\text{CO}_2\text{e}$ and ~0.5 L water used to create
Phase 1 **by >1,000× on day one**, you can pair launching this tool with one concrete
local ecological action in Brunswick County:
- **Plant native longleaf pine / coastal plain pollinator habitat** (even 1–2 native
  *Pinus palustris* or native milkweed/pitcher-friendly rain garden patches sequester
  ~20+ kg $\text{CO}_2$/year at maturity and absorb hundreds of gallons of stormwater).
- **Contribute iNaturalist citizen-science observations** near threatened corridors
  in Brunswick County—directly strengthening the open GBIF/iNaturalist biodiversity
  evidence base that this tool cites!
- **Support verified local land & water stewardship** (e.g., volunteering with or
  sharing open ecological briefs with **The Nature Conservancy's Green Swamp Preserve**,
  **Cape Fear River Watch**, **Coastal Land Trust**, or **Brunswick County Soil &
  Water Conservation District**).

### Lever C: Systemic Ecological Leverage (The 100,000× Net-Positive Multiplier)
The true net-positive power of turning AI onto data center and industrial siting is
**avoided irreversible ecological damage**:
- **1 acre of intact NC coastal-plain pocosin/peat wetland** stores an estimated
  **400–1,000+ metric tons of $\text{CO}_2\text{e}$** in organic soil carbon and filters
  **hundreds of thousands to >1 million gallons** of stormwater/groundwater annually.
- **1 hyperscale data center** persuaded via public-hearing evidence to switch from
  evaporative cooling to **closed-loop / air cooling** saves **300,000 to 1,000,000+
  gallons of freshwater every single day**.

Even helping steer a *single* siting decision, wetland setback, or cooling-system
condition in Brunswick County—or helping another community do so by forking this
open-source tool—offsets the entire lifetime carbon and water footprint of building
and running this project by **millions to one**.
