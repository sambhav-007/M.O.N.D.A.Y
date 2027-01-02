# Project M.O.N.D.A.Y. — Founders IP & Open-Core Governance Checklist

> **Disclaimer:** This document is an internal engineering and governance template, not formal legal counsel. Review with qualified legal counsel before executing binding agreements or incorporating an entity.

## 1. Core Contributors & Attribution

| Contributor | Primary Scope | Attribution |
|---|---|---|
| Siddhant Bhatia | Core architecture, Living Entity UI, system integration | Listed in `NOTICE` & `pyproject.toml` |
| Sambhav Sehgal | AI/ML pipelines, intent routing, research | Listed in `NOTICE` & `pyproject.toml` |
| Samarth Sharma | ML modules, evaluation, neural systems | Listed in `NOTICE` & `pyproject.toml` |
| Shivansh Chandel | Infrastructure, security, platform distribution | Listed in `NOTICE` & `pyproject.toml` |

---

## 2. Open-Core Boundary Matrix

### Public Core — Apache License 2.0
- `core/` (`MasterPlanner`, `SkillRouter`, `SkillRegistry`, `ToolRegistry`, Tier-1/Tier-2 approval gates, contracts)
- `ml/` (Intent classification, Task ETA regression, Memory clustering, Association rules, RL router, closed-form XAI)
- `api/` (Local FastAPI runtime, `/agent/*` and `/ml/*` endpoints)
- `agents/` (Local specialist agents and plugin/skill SDK interfaces)
- `ui/` & `src/` (Local desktop shell and modular client runtime)

### Commercial / Future Tiers — Proprietary (Not Licensed Under Apache 2.0)
- Managed cloud sync and multi-device encrypted state relay
- Enterprise SSO, centralized policy/audit aggregation, and team RBAC
- Hosted high-throughput model gateways and premium third-party enterprise connectors
- Official signed installers, managed mobile APK distribution, and hosted telemetry

### Brand & Visual IP — Reserved
- The **M.O.N.D.A.Y.** name, wordmark, molten-gold 3D Living Entity visual identity, and promotional media assets remain protected under trademark and copyright law (see `NOTICE` and Apache 2.0 Section 6).

---

## 3. Founders IP Assignment & Governance Checklist

- [ ] **Entity Formation:** Decide holding entity (or joint-ownership structure) prior to commercial distribution.
- [ ] **Written IP Assignment Agreement:** Each founder executes a written Intellectual Property Assignment transferring pre-existing and ongoing contributions for M.O.N.D.A.Y. to the designated entity or joint-IP schedule.
- [ ] **Contributor License Agreement (CLA):** Require external contributors to sign an Apache-style Individual/Corporate CLA before merging into commercial-adjacent interfaces.
- [ ] **Trademark Filing:** Register "M.O.N.D.A.Y." wordmark and molten-gold brand mark in relevant jurisdictions.
- [ ] **University / Academic Clearance:** Confirm whether coursework deliverables (`24CSE0316`) carry any institutional IP claims or if student-owned IP applies.
- [ ] **Third-Party Dependency Audit:** Verify license compatibility for all dependencies in `requirements.txt` and `pyproject.toml` (e.g., avoid GPL-3.0 contamination in Apache 2.0 core; keep optional GPL tools strictly optional).
- [ ] **Secret Hygiene:** Confirm `.env`, OAuth client secrets, and local SQLite databases are never committed (`.gitignore` + `.githooks`).
