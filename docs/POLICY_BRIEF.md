# ESG-Screen — Executive Policy Brief

**Audience:** Regulators, stock exchange submission teams, assurance boards, and non-technical policymakers.
**Dataset:** India SEBI BRSR XBRL filings (`FY2024–25` and `FY2025–26`, frozen pre-registration `prereg-v1`, run `g2_full_001`).
**Safeguard Status:** Aggregate-only summary — **zero named companies, zero ticker symbols, zero company or auditor rankings, zero intent attribution** (`S9 Status: PENDING`).

---

## 1. What Was Done
We screened **1,245 of 1,248** publicly filed FY2025–26 SEBI BRSR machine-readable XBRL reports (`99.8%` coverage; 2 blocked, 1 malformed XML) plus **1,150 matched FY2024–25 prior-year filings** — **2,395 filings in total**.

We also published a **free, zero-upload local checker** (`esg-lint` CLI and browser-local XBRL linter) so filers, auditors, and regulators can run the exact same checks *before* submission without uploading sensitive drafts anywhere.

---

## 2. How It Was Done (Plain-English Method)
- **Zero AI / Zero Subjective Scoring:** Every flag comes from **7 deterministic arithmetic, conservation-of-mass, physics, unit-scale, or cross-year comparison rules**. No language models or black-box ESG scores were used.
- **Verified Against Real Taxonomy Units:** Raw XML inspection confirmed that SEBI's unit label `Non-SI:MtCO2e` denotes **metric tonnes CO2e (`tCO2e`)**, not megatonnes. Checks use the actual populated tags (`OtherNonHazardousWasteGenerated`, `WaterWithdrawalBy*`).
- **Pre-Registered & Validated:** Rules were frozen under git tag `prereg-v1` *before* running the full corpus. On our synthetic planted-error benchmark (`validation/planted_errors.py`), all 7 detectors achieved **210/210 true positives and 0/210 false positives**.
- **Automated Safeguards (`S1–S9`):** `publish_guard.py` enforces neutral evidence-only wording (S2), zero individual/company/auditor rankings (S1), minimum group size `n >= 200` with Wilson 95% confidence intervals (S6), and anonymization pending legal review (S9).

---

## 3. Clerical Noise vs. Real Alarm Bells
Not every flagged filing represents a serious problem. Separating routine formatting glitches from substantive errors gives the following picture:

| Category | Count / Denominator | Share (Wilson 95% CI) | What It Means for a Policymaker |
|---|---:|---:|---|
| **Completely Clean (`NO_SIGNAL`)** | `273 / 1,245` | **21.9%** `[19.7–24.3%]` | Passed every single-filing check cleanly (necessary minimum bar, not proof of ground-truth accuracy). |
| **PPP-Only Ratio Quirks** | `267 / 1,245` | **21.4%** `[19.3–23.8%]` | Only purchasing-power-parity adjustment ratios fell outside `[10, 40]` or disagreed across tables; underlying physical totals were clean. |
| **Severe Ratio / Denominator Break\*** | `514 / 1,245` | **41.3%** `[38.6–44.0%]` | Includes **`274` (`22.0%`)** uniform multi-table mismatches (`115` power-of-10 Crore/Lakh/INR scale errors; `159` alternative turnover denominators). |
| **Hard Physical / Mass-Balance Violations\*** | `307 / 1,245` | **24.7%** `[22.3–27.1%]` | **`172`** GHG-to-energy emission-factor impossibilities (`<0.002` or `>2.5 tCO2e/GJ`); **`165`** water or waste mass-balance contradictions. |
| **Any Non-PPP Single-Filing Alarm** | `705 / 1,245` | **56.6%** `[53.9–59.4%]` | Clean (`21.9%`) + PPP-only (`21.4%`) + Non-PPP (`56.6%`) = `100%` of screened FY25–26 filings. |
| **Year-on-Year Revision `> 5%`** | `415 / 1,150` | **36.1%** `[33.4–38.9%]` | Same historical FY24–25 metric changed between original filing and FY25–26 comparative column. |
| **Material YoY Revision `>= 20%`** | `358 / 1,150` | **31.1%** `[28.5–33.9%]` | Prior-year baseline moved by at least one-fifth without a structured restatement flag. |
| **Extreme YoY Revision (`>=10×` / `<=0.1×` / from `0`)** | `145 / 1,150` | **12.6%** `[10.8–14.6%]` | Order-of-magnitude rewrite of the same historical FY24–25 figure across two filings. |

*\*Hard physical/mass-balance and severe ratio/denominator buckets overlap; a single filing can trigger both.*

---

## 4. Does External Assurance Catch the Serious Alarms?
Restricting to S6-eligible tiers (`n >= 200`, Wilson 95% CIs):

| Serious Alarm Bucket | Denominator | `none` (Unassured) | `reasonable` (Assured) |
|---|---|---|---|
| **Hard Physical / Mass-Balance Violations** | FY25–26 filing | `178 / 672` (**26.5%** `[23.3–29.9%]`) | `69 / 325` (**21.2%** `[17.1–26.0%]`) |
| **Uniform Multi-Table Denominator / Scale Error** | FY25–26 filing | `132 / 672` (**19.6%** `[16.8–22.8%]`) | `81 / 325` (**24.9%** `[20.5–29.9%]`) |
| **Any Non-PPP Single-Filing Alarm** | FY25–26 filing | `351 / 672` (**52.2%** `[48.4–56.0%]`) | `201 / 325` (**61.9%** `[56.5–67.0%]`) |
| **Extreme YoY Restatement (`>=10×` / `<=0.1×` / from `0`)** | Matched FY24–25 pair | `88 / 604` (**14.6%** `[12.0–17.6%]`) | `35 / 309` (**11.3%** `[8.3–15.3%]`) |

> **Confounding note:** SEBI phases in reasonable assurance by market capitalization (largest companies first). Large consolidated groups also face complex revenue boundaries (`ALT_TURNOVER_DENOMINATOR` is **27.2%** in `consolidated` filings, `n=217`, vs. **9.7%** in `standalone`, `n=1,028`). These rates are therefore **not** causal evaluations of assurance providers. The practical conclusion is unambiguous: **human assurance alone is not catching basic deterministic XBRL math and unit mismatches at the filing gate.**

---

## 5. Where Our Assessment Itself Can Be Wrong
Transparent error limits prevent over-interpretation:
1. **Legacy waste stockpiles:** Recovering or disposing of historic fly ash, slag, or tailings can legitimately push `recovered + disposed > generated` in a single year.
2. **Un-metered rainwater / recycled greywater:** Plants using captured rainwater or third-party greywater can report water consumption above metered withdrawal.
3. **Industrial process emissions:** Cement calcination, chemical feedstocks, or fugitive refrigerants can push genuine GHG/energy ratios above `2.5 tCO2e/GJ` (though rarely above `1,000 tCO2e/GJ`).
4. **Legitimate restatements:** An extreme `10^7×` cross-year jump can actually reflect *progress* — correcting a prior-year unit mistake during assurance onboarding or expanding reporting boundaries.
5. **Alternative revenue definitions:** Non-power-of-10 uniform multipliers (`~1.75×`, `~1.94×`) often stem from dividing intensity by *Total Income* or *consolidated* revenue while tagging *standalone* `Turnover`.
6. **XBRL formatting / `decimals` edge cases:** Unusual inline scaling or custom extensions can cause edge-case mismatches; the linter prints raw XML line numbers for human review.
7. **False negatives (`NO_SIGNAL`):** Passing all 7 checks proves *internal arithmetic consistency* only — never ground-truth accuracy of underlying site measurements.

---

## 6. Two-Point Fix for Stock Exchange Portals
1. **Add a deterministic pre-submission gate:** Run the 7 arithmetic, mass-balance, emission-factor, unit-scale, and denominator rules *before* accepting an XBRL upload, and offer filers a zero-upload checker right on the portal.
2. **Add explicit restatement and stockpile tags:** Require a structured reason code whenever a prior-year comparative figure shifts by `>5%`, and add tags for legacy waste stockpile drawdowns and rainwater/recycled water inputs so legitimate operations do not trigger false alarms.
