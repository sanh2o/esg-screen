# Reproducible Tables — `g2_full_001`

Generated deterministically by `src/analysis/build_tables.py` from `esg_screen.sqlite`.
All tables enforce S1 (no company/auditor rankings), S2 (neutral evidence language), and S6 (`n >= 200` before computing rates or Wilson 95% CIs).

- `table1_denominator.csv` — exact screening denominator ledger
- `table2_detectors_and_rules.csv` — finding and unique-filing counts per detector rule
- `table3_denom_root_causes.csv` — `T1-DENOM-SCALE` root-cause classification counts
- `table4_energy_ppp_buckets.csv` — FY2025–26 Energy PPP/INR ratio distribution
- `table5_assurance_tiers.csv` — alphabetically sorted assurance tiers (`BELOW_N200_COUNTS_ONLY` until G2)
- `table6_h1_turnover_stratified.csv` — H1 stratified by CY turnover quartile & half × assurance tier
- `table7_boundary_stratified.csv` — `consolidated` vs `standalone` reporting-boundary stratification
