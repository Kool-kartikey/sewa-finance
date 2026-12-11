---
title: SEWA Finance API
emoji: 💰
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
---

# S.E.W.A. Finance

Adaptive personal finance planning engine (India-first, globally extensible) designed as:
1. A deployable, CPU-first personal finance planning product (no mandatory LLM API or bank-scraping).
2. A reproducible ML engineering portfolio.
3. A potential M.Sc. Informatics dissertation at IIC, University of Delhi (subject to supervisor and programme approval).

## Status

- **Current Phase:** Phase 0 (Specification, workspace audit, source manifest, accounting contract, decision log).
- **Implementation:** No domain engine, ML model, API, or UI is implemented yet. No accuracy or savings outcomes are claimed.

## Repository Structure

```
sewa-finance/
  README.md
  AGENTS.md
  docs/
    MASTER_SPECIFICATION.md
    DECISIONS.md
    RESEARCH_PROTOCOL.md
  configs/
    regions/
      IN.yaml
      US.yaml
      default.yaml
    taxonomy.yaml
  data/
    README.md
    manifests/
      sources.csv
  .gitignore
  .env.example
```

## Governing Rules

See [`AGENTS.md`](AGENTS.md) for permanent engineering, financial-safety, privacy, and research-integrity rules, and [`docs/MASTER_SPECIFICATION.md`](docs/MASTER_SPECIFICATION.md) for the proposed system specification.
