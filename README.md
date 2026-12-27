# ESG-Screen & `esg-lint`

**Live Observatory (6 Tabs) & Browser-Local Zero-Upload Linter:** https://sanh2o.github.io/esg-screen/
**Executive Policy Brief (non-technical summary):** [`docs/POLICY_BRIEF.md`](docs/POLICY_BRIEF.md)
**Baseline examples (`S9 PENDING`):** https://sanh2o.github.io/esg-screen/#cases
**Methodology & Where We Can Be Wrong:** https://sanh2o.github.io/esg-screen/#methodology

A **zero-LLM, deterministic forensic integrity screen and pre-filing XBRL linter** for corporate sustainability disclosures — starting with India's entire FY2024–26 SEBI BRSR XBRL universe (`n = 2,395` filings screened under frozen pre-registration [`prereg-v1`](preregistration/PREREG_V1.md)).

> **Core principle:** *"No signal is also a result."* Every finding measures checkable arithmetic, physical-bound, conservation-of-mass, unit-scale, or cross-year comparison consistency inside publicly filed machine-readable XBRL documents. Zero intent attribution, zero company rankings, zero auditor rankings.

## Review v3 · 90 decisions across 60 filings

[Revised dashboard](https://sanh2o.github.io/esg-screen/#review) · [Method](preregistration/REVIEW_V3.md) · [Rule counts](site/data/review_v3.csv) · [Reasons](site/data/review_v3_reasons.csv)

Of 18 priority flags, nine reporting conflicts and five inconclusive comparisons remain open. Four flags closed. Of 72 potential disclosure matches, we retained 70 and reopened two with partial explanations. The queue now holds **6,945 open findings across 1,010 filings**, down from 6,947 across 1,011. The targeted review cannot establish a corpus-wide error rate. Source filings and previous results remain unchanged.

## Archived review v2 · 27 December 2026

[Archived counts](site/data/review_v2.json) · [Method](preregistration/REVIEW_V2.md) · [All rules](site/data/review_v2.csv) · [Reasons](site/data/review_reasons.csv)

We reproduced 7,334 flags from the frozen baseline. After unit checks (315) and relevant note matches (72), 6,947 remain open in 1,011 filings. These include 3,062 scale leads, 705 arithmetic differences under the tagged inputs, and 3,180 other checks. Of the 330 original emissions flags, 31 remain after normalization. For 223 of the 299 cleared alerts, this uses the project's BRSR interpretation of MtCO2e as tonnes. The post hoc review revisits flagged rows only. The original preprint, tables, CLI and browser checks reflect the frozen method.

Run `python src/analysis/review_v2.py --root PATH` with the baseline database and cached XML to generate separate audit records. Only aggregate counts are distributed.

## Headline Findings (`g2_full_001`, Frozen `prereg-v1`)

| Question | Result | Details |
|---|---|---|
| **Denominator** | `1,245 / 1,248` (`99.8%`) | `273` (`21.9%`) passed all single-filing checks cleanly (`NO_SIGNAL`); `1,150` matched FY24–25 ↔ FY25–26 pairs checked |
| **H1 · Assurance tiers** (`S6 n >= 200`) | `reasonable`: **`84.6%`** `[80.3–88.1%]` (`n=325`) vs. `none`: **`82.6%`** `[79.5–85.3%]` (`n=672`) | Overlapping Wilson 95% CIs *(observational tiers with different coverage and reporting scope)* |
| **H1 · Reporting boundary** | `ALT_TURNOVER_DENOMINATOR`: **`27.2%`** (`consolidated`, `n=217`) vs. **`9.7%`** (`standalone`, `n=1,028`) | Nearly **3× higher** in consolidated filings |
| **H2 · Unit & scale** | `T1-DENOM-SCALE`: **`22.0%`** (`274 / 1,245`, `[19.8–24.4%]`) · Energy PPP/INR outside `[15, 30]`: **`43.1%`** (`469 / 1,089`, `[40.2–46.0%]`) | Includes `312` Energy PPP/INR ratios off by `>= 10^4×` (`Lakhs/Crores` vs `INR`) |
| **H3 · Prior-year changes** | **`36.1%`** (`415 / 1,150` pairs, `[33.4–38.9%]`) | `727` metric shifts `> 5%` (`186` shifts `>= 10×`, `<= 0.1×`, or from `0`) |
| **Validation** | **`210 / 210` TP (`100.0%`), `0 / 210` FP (`0.0%`)** | All 7 deterministic detectors pass `validation/planted_errors.py` |

## Use `esg-lint` Locally (Zero Uploads)

### Option 1 — Browser-Local (Zero Install)
Open **https://sanh2o.github.io/esg-screen/#linter** (or standalone [`site/linter.html`](site/linter.html)) and drop any BRSR `.xml` file (plus optional prior-year `.xml` for `T1-VINTAGE-DRIFT`). **Zero bytes leave your browser.**

### Option 2 — Python CLI
```bash
pip install git+https://github.com/sanh2o/esg-screen.git
esg-lint lint filing_fy25_26.xml --prior filing_fy24_25.xml --json
```
Exit code is `0` if clean or `2` if deterministic findings are detected (with exact XML line numbers and SHA-256 hash).

## Seven Deterministic Detectors (`prereg-v1`)
1. `T1-ENERGY-ARITH` (`0.1.0`) — renewable + non-renewable sums, sub-sources, intensity vs turnover, negativity
2. `T1-WATER-MASS` (`0.1.1`) — withdrawal sub-sums, `consumption/discharge <= withdrawal`, intensity
3. `T1-WASTE-MASS` (`0.1.1`) — category sums (incl. `OtherNonHazardousWasteGenerated`), mass balance, intensity
4. `T1-GHG-PHYSICS` (`0.2.0`) — S1+S2 / S3 intensity, implied EF `[0.002, 2.5] tCO2e/GJ`, PPP range & `10%` spread
5. `T1-SCALE-UNIT` (`0.1.1`) — `xbrli:pure` fraction vs `%` mixing, `> 100.5%` share, `renewable > total`
6. `T1-DENOM-SCALE` (`0.2.0`) — uniform multi-table root-cause diagnosis (`1e7`, `1e5`, `1e6`, `1e-7`, `1e-5`, `ALT_TURNOVER_DENOMINATOR`)
7. `T1-VINTAGE-DRIFT` (`0.1.0`) — prior-year `DPYMain` vs prior filing `DCYMain` (`> 5%` shift)

*Note on SEBI unit tags:* `Non-SI:MtCO2e` in SEBI's BRSR XBRL taxonomy denotes **metric tonnes CO2e** (`tCO2e`), confirmed directly against combustion/grid emission factors.

## Safeguards & Scope (`S9 Status: PENDING`)
- **Aggregate-only release:** This repository contains zero named companies, zero filing IDs (`doc_key`s), zero row-level findings, and zero cached XMLs.
- **Automated guards (`S1–S9`):** Enforced by [`src/guards/publish_guard.py`](src/guards/publish_guard.py) in CI.
- **Reproducible tables & preprint:** [`tables/`](tables/) (`table1`–`table7`), [`paper/PAPER_DRAFT_001.md`](paper/PAPER_DRAFT_001.md), [`preregistration/PREREG_V1.md`](preregistration/PREREG_V1.md), [`docs/SHORT_60S.md`](docs/SHORT_60S.md).

## License
- **Source code:** MIT License (see [`LICENSE`](LICENSE)).
- **Aggregate tables & prose (`paper/`, `tables/`, `docs/`):** CC BY 4.0.
