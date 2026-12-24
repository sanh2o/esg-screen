# ESG-Screen in 60 Seconds

**One corpus, one result:** Across **India's entire FY2025–26 NSE SEBI BRSR XBRL universe** (`1,245/1,248` filings screened + `1,150` matched FY2024–25 pairs, **`prereg-v1`**, `128 MB` gzipped, `$0` LLM spend):
- **Assurance paradox (H1, S6 `n >= 200`):** Filings with **`reasonable` assurance (`n=325`)** had **`84.6%` `[80.3–88.1%]`** with `>= 1` deterministic signal vs **`82.6%` `[79.5–85.3%]`** for **`unassured` (`n=672`)** *(note: sequential market-cap mandate confounds causal claims — the operational finding is that XBRL submission gates miss deterministic math/unit errors regardless of tier)*.
- **Unit & scale errors (H2):** **`22.0%` (`274/1,245`)** have multiple intensity tables uniformly off by the exact same factor (`10^7×`, `10^5×`, `10^-7×`, or alternate turnover denominator), and **`43.1%` (`469/1,089`)** report an Energy PPP/INR ratio outside `[15, 30]` (incl. `312` off by `>= 10^4×`).
- **Silent YoY restatements (H3):** **`36.1%` (`415/1,150`)** of matched pairs shifted `> 5%` on at least one core metric between FY24–25 `DCYMain` and FY25–26 `DPYMain` (`186` shifts `>= 10×` / `<= 0.1×` / from `0`).
- **Clean denominator preserved:** **`273/1,245` (`21.9%`)** passed every single-filing check cleanly (`NO_SIGNAL`).

**Reusable zero-upload tools:** CLI `esg-lint` (`src/cli.py`) + single-file browser linter (`site/linter.html`). All 7 detectors validated at **`30/30` TP, `0/30` FP** (`210 TP + 210 TN`). Full baseline: `paper/PAPER_DRAFT_001.md`.
