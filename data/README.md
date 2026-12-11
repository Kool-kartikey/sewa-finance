# S.E.W.A. Finance — Data Governance & Manifests

## Rules
1. **No raw data in Git.** Never commit personal finance records, raw external datasets, or credentials.
2. **Audit before training.** Every external source must be catalogued in [`manifests/sources.csv`](manifests/sources.csv) and pass license, privacy, and observation-completeness checks before any model training.
3. **Unknowns stay `unknown`.** Never fabricate checksums, user counts, licenses, or observation durations.
4. **Synthetic fixtures** (for Phase 1+ unit/property tests) are stored separately under `tests/fixtures/` and must never be reported as real-world behavioral evidence.
