# Pre-Registration v1 (FROZEN) — ESG-Screen (`prereg-v1`)

**Frozen:** 2026-12-24 · **Git tag:** `prereg-v1` (local repository only; zero remote pushes) · **Applies to:** Gate G2 full FY2024–25 + FY2025–26 India NSE SEBI BRSR XBRL harvest (`~2,459` filings)

## 1. Frozen Detector Versions & Rule Thresholds
No threshold below may be altered on the Gate G2 evaluation set without opening a new `prereg-v2` addendum.

| Detector | Version | Key Frozen Thresholds |
|---|---|---|
| `T1-ENERGY-ARITH` | `0.1.0` | Total/sub-source mismatch: `rel_diff > 0.02 AND abs_diff > 1.0 GJ`; intensity mismatch: `rel_diff > 0.05`; negative energy `< 0` |
| `T1-WATER-MASS` | `0.1.1` | Withdrawal sub-source sum (`WaterWithdrawalBy*` / `From*`): `rel_diff > 0.02 AND abs_diff > 1.0 kL`; `consumption > withdrawal * 1.02 AND diff > 1.0 kL`; `discharge > withdrawal * 1.02 AND diff > 1.0 kL`; intensity: `rel_diff > 0.05` |
| `T1-WASTE-MASS` | `0.1.1` | Category sum (incl. `OtherNonHazardousWasteGenerated`), recovered & disposed sub-sums: `rel_diff > 0.02 AND abs_diff > 0.5 t`; mass balance: `rec + disp > gen * 1.05 AND diff > 1.0 t`; intensity: `rel_diff > 0.05` |
| `T1-GHG-PHYSICS` | `0.2.0` | S1+S2 & S3 intensity: `rel_diff > 0.05`; implied EF `(S1+S2)/NonRenGJ` outside `[0.002, 2.5] tCO2e/GJ` (`non_ren > 100 GJ`); PPP/INR ratio outside `[10.0, 40.0]`; cross-table PPP spread `> 10%` |
| `T1-SCALE-UNIT` | `0.1.1` | `xbrli:pure` bounded share `> 100.5` or `renewable > total * 1.01`; mixed `(0, 0.999)` and `(1.5, 100.0]` on bounded CamelCase rate/percentage tags (excl. `LTIFR`, `GreenCredits`, `Generated`) |
| `T1-DENOM-SCALE` | `0.2.0` | `>= 2` intensity tables mismatched `> 5%` with ratio spread `<= 5%`; root causes `1e7`, `1e6`, `1e5`, `1e-7`, `1e-5` (`±5%` band) vs `ALT_TURNOVER_DENOMINATOR` |
| `T1-VINTAGE-DRIFT` | `0.1.0` | FY_t `DPYMain` vs FY_t-1 `DCYMain` on 6 core metrics: `rel_diff > 0.05` (`high >= 10x / <= 0.1x`, `medium >= 20%`, `low 5–20%`) |

**Validation benchmark locked at freeze:** `validation/planted_errors.py` (`seed=42`, `210 TP + 210 TN`): **all 7 detectors `30/30` TP (`100.0%`), `0/30` FP (`0.0%`)**.

## 2. Pre-Registered Hypotheses (Gate G2 Evaluation)
- **H1 (Assurance Tier Consistency):** Compare filing-level deterministic inconsistency rates across `reasonable`, `limited`, `mixed`, and `none` assurance tiers (strictly S6: rate & Wilson 95% CI reported **only** for tiers with `n >= 200`, alphabetical default sort).
- **H2 (Unit & Scale Error Prevalence):** Estimate prevalence (with Wilson 95% CIs) of `T1-DENOM-SCALE` root causes (`CRORES_VS_INR_1E7`, `LAKHS_VS_INR_1E5`, `TURNOVER_IN_CRORES_1E-7`, `ALT_TURNOVER_DENOMINATOR`) and Energy PPP/INR ratios outside `[15, 30]`.
- **H3 (Silent Cross-Year Restatements):** Estimate prevalence of `> 5%` and `>= 10x` metric shifts between adjacent FY2024–25 `DCYMain` and FY2025–26 `DPYMain` across all matched pairs.
- **H4 (Cross-Jurisdiction Comparator Readiness):** Document machine-readability and denominator consistency across India SEBI BRSR XBRL, US SEC EDGAR XBRL, US EPA GHGRP, and EU CSRD/ESRS (once reachable).

## 3. Safeguards & Stopping Rules
- S1–S9 (`src/guards/publish_guard.py`) enforced on every exported table and report.
- `MIN_FREE_DISK_GB = 100.0` enforced before every download in `scale_run.py`.
- **No signal is also a result.** Exact clean and `NOT_SCREENED:<reason>` denominators always reported.
