# Review v3 | Decisions on 90 selected findings

This post hoc review builds on the frozen prereg-v1 baseline and the automated review v2. We checked 18 priority flags and 72 candidate disclosure matches from 60 current filings. The selection was targeted and cannot estimate error rates in the full dataset.

## Changes to the open queue

- Of 18 priority flags, nine were conflicting figures in the reporting documents, five remained inconclusive, three had a supporting explanation and one was an exact unit conversion. We kept the nine conflicts and five unresolved comparisons open.
- Of 72 automatic disclosure matches, 70 had relevant disclosure language. Two explanations covered only part of the movement. We reopened both.
- The previous queue held 6,947 findings. Four closures and two reopenings leave 6,945 across 1,010 current filings. The changes affect six prior-year comparisons. A further 84 decisions confirm or refine classifications without changing queue membership.

## Reading the totals

The original 7,334 flags comprise 389 set aside and 6,945 still open. The 389 include 316 unit or applicability checks and 73 explained or disclosed changes. A disclosed change may correct an earlier error. It does not establish the accuracy of the replacement amount.

The open groups are mutually exclusive. The nine reporting conflicts include three disposal sums and six cross-year conflicts. The other 702 arithmetic differences rely on tagged turnover. A possible scale fit remains a lead, and the remaining 3,172 checks include the two partial explanations. The 637 open cross-year flags comprise six conflicts and 631 other checks. Distinct filings can overlap across rules. "Before" denotes the frozen finding population, with subcounts showing the current disposition of that population.

## Method and limits

We compared the underlying XML amounts, file hashes, units, periods, identifiers and relevant notes. Selected comparisons also used the issuer's published report. Unit conventions and screening thresholds are described in REVIEW_V2.md. This work tests documents and internal consistency only. The nine conflicts do not establish intent or identify which figure should replace a conflicting amount. The original CLI and browser linter still apply the frozen rules.

To reproduce the overlay using the private inputs, run `python src/analysis/review_v3.py --root PATH --decisions DECISIONS_CSV` with the reviewed v2 snapshot and approved ledger. The script verifies source hashes and requires the exact selected rows, reference values, XML locations and decision counts before it writes a separate snapshot. Only aggregate outputs are distributed.
