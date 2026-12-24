# Deterministic Integrity Screening of Corporate Sustainability XBRL Filings: A Pre-Registered Multi-Year Baseline of India's SEBI BRSR Universe (`n = 2,395`)

**Working Paper Draft `PAPER_DRAFT_001` · Date:** 2026-12-24 · **Pre-Registration:** `prereg-v1` (frozen detector versions & thresholds, zero post-hoc tuning) · **Safeguards:** S1–S9 clean (`S9 Status: PENDING`; zero company rankings, zero auditor rankings, zero intent claims)

## Abstract
Machine-readable corporate sustainability disclosures are expanding rapidly under mandatory regimes such as India's SEBI Business Responsibility and Sustainability Report (BRSR) Core and the EU CSRD/ESRS. Yet schema validity alone does not guarantee arithmetic, physical, or cross-year consistency. We introduce **ESG-Screen** and its reusable zero-upload pre-filing linter **`esg-lint`** (`v0.2.0`), comprising seven deterministic checks covering energy arithmetic, water and waste conservation of mass, implied greenhouse-gas emission factors (`tCO2e / GJ`), purchasing-power-parity (PPP) consistency, pure-unit scaling, uniform multi-table turnover-denominator mismatches (`T1-DENOM-SCALE`), and cross-year vintage drift (`T1-VINTAGE-DRIFT`). Validated on a synthetic planted-error benchmark (`210 TP + 210 TN`, `seed = 42`), all seven detectors achieve **`100.0%` true-positive rate and `0.0%` false-positive rate**. Applied under frozen pre-registration (`prereg-v1`) to **`1,245 / 1,248` (`99.8%`)** live FY2025–26 NSE BRSR XBRL filings and **`1,150`** matched FY2024–25 ↔ FY2025–26 pairs (`$0` LLM spend, `128 MB` gzipped), we find: (1) **`273 / 1,245` (`21.9%`)** pass all single-filing checks cleanly (*no signal is also a result*); (2) **`415 / 1,150` (`36.1%`, Wilson 95% CI `[33.4–38.9%]`)** matched pairs exhibit `> 5%` prior-year shifts (`186` shifts `>= 10×`, `<= 0.1×`, or from zero); (3) **`274 / 1,245` (`22.0%`, `[19.8–24.4%]`)** show uniform multi-table intensity mismatches, and **`469 / 1,089` (`43.1%`, `[40.2–46.0%]`)** Energy PPP/INR ratios fall outside `[15, 30]`; and (4) **`consolidated` filings (`n = 217`) exhibit `ALT_TURNOVER_DENOMINATOR` mismatches at nearly three times the rate of `standalone` filings (`27.2%` vs. `9.7%`, `n = 1,028`)**. Overall composite signal rates show overlapping 95% Wilson CIs between `reasonable`-assured (`84.6% [80.3–88.1%]`, `n = 325`) and unassured (`82.6% [79.5–85.3%]`, `n = 672`) filings. Because SEBI mandates assurance sequentially by market capitalization, we draw no causal claim regarding assurance effectiveness; the direct operational conclusion is that XBRL submission gates currently lack automated deterministic validation prior to filing.

---

## 1. Introduction & Dual-Utility Design
Mandatory ESG assurance regimes require both companies and auditors to reconcile physical quantities (GJ, kL, tonnes, `tCO2e`) against financial denominators (INR turnover) inside structured XBRL instance documents. Prior audit work often relies on costly manual PDF reading or opaque LLM extraction. **ESG-Screen** adopts the opposite design:

1. **Deterministic first:** classical conservation of mass, thermodynamic/combustion emission-factor bounds, arithmetic sums, unit-scale invariance, and vintage diffs run on CPU in milliseconds per filing (`$0` LLM spend).
2. **Exact provenance:** every finding records XML tag, context ID, line number, reported vs. expected value, relative difference, detector version, threshold, source URL, and SHA-256 hash.
3. **Dual utility:** the same seven checks power both a pre-registered corpus baseline and **`esg-lint`**, a zero-upload CLI and single-file browser-local linter that preparers and auditors can run *before* filing.

## 2. Data, Comparators & Exact Denominators
- **Primary live corpus (`nse_brsr_in`):** Deduplicated NSE indices yielded **`1,248`** FY2025–26 and **`1,211`** FY2024–25 (submitted `2025-04-01..2026-03-31`) XBRL XML filings. Only `.xml.gz` files were cached (`128 MB`, zero PDFs).
- **Exact FY2025–26 denominator:** `1,245` screened (`99.8%`), `2` `NOT_SCREENED:fetch_blocked`, `1` `NOT_SCREENED:corrupt_xml`, **`273` `NO_SIGNAL` (`21.9%`)**, **`972` `CANDIDATE` (`78.1%`)**.
- **Matched longitudinal pairs:** `1,150` FY2024–25 ↔ FY2025–26 pairs checked for `T1-VINTAGE-DRIFT`.
- **Unit verification note:** In SEBI's BRSR XBRL taxonomy, unit measure `Non-SI:MtCO2e` denotes **metric tonnes CO2e** (`tCO2e`), confirmed directly against combustion/grid emission factors across real filings.
- **Cross-jurisdiction comparators:** `sec_edgar_us` (`data.sec.gov/api/xbrl/companyfacts/`, verified on `AAPL`, `MSFT`, `XOM` with max-`end` alias selection) and `epa_ghgrp_us` (`data.epa.gov/efservice/`, deduplicated `(facility_id, year)` endpoint). `xbrl_eu_esrs` (`filings.xbrl.org`) remains a documented skeleton pending non-throttled egress (TLS handshake timed out from CI/probe host on 2026-12-24).

## 3. Frozen Methodology (`prereg-v1`)
Before running `g2_full_001`, all seven detectors and thresholds were frozen in `preregistration/PREREG_V1.md` and locally git-tagged `prereg-v1`:

| Detector | Version | Core Rule Class | Planted TP / FP |
|---|---|---|---:|
| `T1-ENERGY-ARITH` | `0.1.0` | Energy sums, sub-sources, intensity vs turnover, negativity | `30/30` · `0/30` |
| `T1-WATER-MASS` | `0.1.1` | Withdrawal sub-sums, `consumption/discharge <= withdrawal`, intensity | `30/30` · `0/30` |
| `T1-WASTE-MASS` | `0.1.1` | Category sums (incl. `OtherNonHazardousWasteGenerated`), mass balance, intensity | `30/30` · `0/30` |
| `T1-GHG-PHYSICS` | `0.2.0` | S1+S2 / S3 intensity, implied EF `[0.002, 2.5] tCO2e/GJ`, PPP range & `10%` spread | `30/30` · `0/30` |
| `T1-SCALE-UNIT` | `0.1.1` | `xbrli:pure` fraction vs `%` mixing, `> 100.5%` share, `ren > total` | `30/30` · `0/30` |
| `T1-DENOM-SCALE` | `0.2.0` | `>= 2` tables uniformly off `> 5%` (`spread <= 5%`) classified into root cause | `30/30` · `0/30` |
| `T1-VINTAGE-DRIFT` | `0.1.0` | FY25–26 `DPYMain` vs FY24–25 `DCYMain` (`> 5%` shift) | `30/30` · `0/30` |

## 4. Empirical Findings (`g2_full_001`, `7,334` Total Findings)

### 4.1 Hypothesis H1 — Assurance Tier Consistency (S6 `n >= 200`, Wilson 95% CIs)
| Assurance Tier | `n` | With Any Signal | Flagged Rate | Wilson 95% CI | S6 Status |
|---|---:|---:|---:|---:|---|
| `limited` | `79` | `67` | — | — | `BELOW_N200_COUNTS_ONLY` |
| `mixed` | `148` | `131` | — | — | `BELOW_N200_COUNTS_ONLY` |
| `none` | `672` | `555` | `82.6%` | `[79.5% – 85.3%]` | `OK_N_GE_200` |
| `reasonable` | `325` | `275` | `84.6%` | `[80.3% – 88.1%]` | `OK_N_GE_200` |
| `unknown` | `21` | `20` | — | — | `BELOW_N200_COUNTS_ONLY` |

Excluding PPP rules (`NON_PPP_ANY_SIGNAL`), `none` stands at `67.1% [63.5–70.6%]` vs. `reasonable` at `72.6% [67.5–77.2%]`. On hard physical bounds, `reasonable` shows lower point estimates (`GHG_ENERGY_EF_IMPOSSIBLE`: `10.8%` vs. `15.0%`; `WATER_DISCHARGE_EXCEEDS_WITHDRAWAL`: `0.3%` vs. `1.5%`), though all 95% Wilson CIs overlap.

### 4.2 Turnover-Quartile & Reporting-Boundary Stratification (`table6`–`table7`)
- **By CY turnover quartile (`n = 310–311` per quartile):** Composite `ANY_SIGNAL` rates remain flat across firm size (`Q1=82.3%`, `Q2=84.5%`, `Q3=86.1%`, `Q4=84.6%`). However, **`T1-DENOM-SCALE` spikes in the smallest quartile (`Q1`: `37.1%` vs. `14.5%–18.4%` in `Q2–Q4`)**, consistent with Crore/Lakh unit-entry slips among smaller filers, while **`GHG_ENERGY_EF_IMPOSSIBLE` is lowest in the largest quartile (`Q4`: `10.3%` vs. `14.8%–15.2%` in `Q1–Q3`)**.
- **By median half × assurance tier:** `above_median / reasonable` (`n = 245`) records **`84.5% [79.4–88.5%]`** vs. `below_median / none` (`n = 471`) at **`82.2% [78.5–85.4%]`** (`above_median / none n=197` and `below_median / reasonable n=80` are counts-only per S6).
- **By reporting boundary (`consolidated n = 217` vs. `standalone n = 1,028`):**
  - **`ALT_TURNOVER_DENOMINATOR`:** **`27.2%` in `consolidated`** vs. **`9.7%` in `standalone`** — nearly **`3×` higher** in consolidated filings, directly supporting the boundary-mismatch mechanism.
  - **`T1-DENOM-SCALE` overall:** **`31.8%` (`consolidated`)** vs. **`19.9%` (`standalone`)**.
  - **`WASTE_MASS_BALANCE_VIOLATION`:** `6.9%` (`consolidated`) vs. `9.4%` (`standalone`).

### 4.3 Hypothesis H2 — Unit/Scale Root Causes & Energy PPP/INR Distribution
- **`T1-DENOM-SCALE` (`274 / 1,245 = 22.0% [19.8–24.4%]`):** `ALT_TURNOVER_DENOMINATOR` (`159`), `CRORES_VS_INR_1E7` (`38`), `TURNOVER_IN_CRORES_1E-7` (`26`), `LAKHS_VS_INR_1E5` (`21`), `TURNOVER_IN_LAKHS_1E-5` (`17`), `MILLIONS_VS_INR_1E6` (`13`).
- **Energy PPP/INR ratio (`n = 1,089`):** **`620` (`56.9% [54.0–59.8%]`)** inside `[15, 30]`; **`469` (`43.1% [40.2–46.0%]`)** outside (`>= 1e4`: `312`, `0.1–10`: `109`, `< 0.1`: `22`, `100–1e4`: `18`, `40–100`: `4`, `10–15`: `3`, `30–40`: `1`).

### 4.4 Hypothesis H3 — Silent Cross-Year Restatements (`n = 1,150` Pairs)
**`415 / 1,150` (`36.1% [33.4–38.9%]`)** matched pairs shifted `> 5%` on at least one core metric (`727` metric shifts: `high` `>= 10× / <= 0.1× / prior=0`: **`186`**, `medium` `20%–10×`: **`378`**, `low` `5–20%`: **`163`**). By metric: `TotalVolumeOfWaterConsumption` (`193`), `TotalEnergyConsumedFromRenewableAndNonRenewableSources` (`184`), `TotalWasteGenerated` (`129`), `TotalScope1Emissions` (`119`), `TotalScope2Emissions` (`102`).

### 4.5 Hard Physical & Mass-Balance Counts
`GHG_ENERGY_EF_IMPOSSIBLE=330`, `WASTE_MASS_BALANCE_VIOLATION=146`, `WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL=66`, `WATER_DISCHARGE_EXCEEDS_WITHDRAWAL=20`, `PURE_UNIT_SCALE_CONTRADICTION=17`, `WASTE_DISPOSED_SUM_MISMATCH=3`.

## 5. Pre-Filing Tooling (`esg-lint`)
Both the Python CLI (`src/cli.py`) and zero-upload browser-local HTML checker (`site/linter.html` and the embedded browser linter) execute all seven checks locally in `< 1 s` with zero server uploads.

## 6. Confounding, Limitations & Governance
- **Non-causal observational design:** Sequential market-cap rollout of SEBI BRSR Core assurance prevents causal claims about assurance quality; future work should incorporate industry/sector (NIC) and plant-count controls.
- **Boundary tags:** `ReportingBoundary` identifies standalone vs. consolidated statements inside BRSR XML, but cannot detect silent restatements accompanied by disclosed boundary footnotes in narrative PDFs (PDFs excluded in Gate G2 by design).
- **Safeguards:** S1–S9 enforced programmatically (`publish_guard.py`). **`S9 Status: PENDING`** — zero formal named public case records may be released prior to independent legal advice and 4 green guard weeks.

## 7. Reproducibility & Tables
All reproducible CSV tables reside in `tables/`: `table1_denominator.csv`, `table2_detectors_and_rules.csv`, `table3_denom_root_causes.csv`, `table4_energy_ppp_buckets.csv`, `table5_assurance_tiers.csv`, `table6_h1_turnover_stratified.csv`, and `table7_boundary_stratified.csv`.
