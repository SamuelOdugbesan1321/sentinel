# Sentinel

A real-time AI governance and monitoring platform for credit scoring and fraud
detection models in financial institutions (Senior Capstone Project).

Sentinel observes the outputs of a deployed model (features, score, decision,
timestamp, protected-attribute proxies), computes drift and fairness metrics on
rolling windows, evaluates configurable policy rules, and keeps a hash-chained
audit trail. It does not need access to the model internals.

## Repository layout

    backend/    FastAPI services (ingestion, drift, fairness, policy, audit)
    frontend/   React dashboard (Vite)
    db/         SQL schema and database setup
    docs/       requirements, architecture diagrams, rule-syntax specification
    data/       benchmark datasets (git-ignored, see data/README.md)

## Scope and limitations

Sentinel is a research prototype. It uses only public or synthetic data and does
not certify compliance with any regulation (SR 11-7, EU AI Act, or otherwise).

## Status

Project Status Update 1 in progress: environment setup.
