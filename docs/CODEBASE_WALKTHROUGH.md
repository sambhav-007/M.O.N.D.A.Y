# Codebase Walkthrough, Folder Structure & API Reference

This document provides a folder structure reference, major execution path walkthrough, REST API schema reference, and database model specification for **Project M.O.N.D.A.Y.**

---

## 1. Directory Structure Reference

```text
M.O.N.D.A.Y/
├── .github/
│   └── workflows/
│       └── ci.yml               # GitHub Actions CI/CD matrix pipeline
├── agents/                      # Specialized worker agent implementations
│   ├── audio_summarizer_agent.py
│   ├── browser_agent.py
│   ├── coder_agent.py
│   ├── comms_agent.py
│   ├── computer_agent.py
│   ├── document_agent.py
│   ├── habit_agent.py
│   ├── memory_agent.py
│   ├── public_api_agent.py
│   ├── vision_agent.py
│   └── voice_agent.py
├── api/                         # FastAPI REST Server
│   ├── __init__.py
│   └── main.py                  # Server routes, lifespan loader, CORS
├── assets/                      # Static brand, image, and voice resources
├── common/                      # Shared preprocessing, metrics, and IO utilities
│   ├── io.py
│   ├── metrics.py
│   └── preprocessing.py
├── core/                        # Master Planner, DAG Engine, Security, Autonomy
│   ├── autonomy.py
│   ├── config.py
│   ├── planner.py
│   ├── security.py
│   ├── task_dag_engine.py
│   └── tool_registry.py
├── data/                        # Local memory SQLite DBs, synthetic CSVs, plugins
│   ├── action_history.json
│   ├── plugins/
│   └── synthetic/
├── datagen/                     # Synthetic cold-start data generators
│   ├── action_logs.py
│   ├── commands.py
│   ├── config.py
│   └── generate.py
├── docs/                        # Private single-source-of-truth documentation suite
├── ml/                          # Classical ML & RL model components (2.1 to 2.6)
│   ├── association_rules.py
│   ├── intent_classifier.py
│   ├── memory_clustering.py
│   ├── rl_router.py
│   ├── task_eta_regression.py
│   ├── voice_cloner.py
│   └── xai_explainer.py
├── models/                      # Saved pre-trained .joblib model artifacts
├── notebooks/                   # Jupyter evaluation notebooks (2.1 to 2.6)
├── reports/                     # Generated evidence PNG plots, CSVs, and synthesis report
├── tests/                       # Automated unittest suite (test_core, test_ml, test_api, test_harness)
├── ui/                          # Web GUI 3D Canvas entity dashboard (index.html)
├── app.py                       # CLI application launcher
├── cli.py                       # CLI argument handler
├── harness.py                   # Unified single-command system integration benchmark
├── pyproject.toml               # Build metadata and ruff/coverage config
├── pytest.ini                   # Pytest discovery settings
└── requirements.txt             # Python dependency manifest
```

---

## 2. Major Code Paths & Walkthroughs

### Walkthrough A: Single Command Intent-to-Agent Execution Path

1. User calls `http://localhost:8000/agent/execute` with payload `{"command": "organize Downloads folder", "user_approved": true}`.
2. `api/main.py` invokes `MasterPlanner.process_command()`.
3. `MasterPlanner` calls `predict_intent()` in `ml/intent_classifier.py`.
4. Result: `intent = "desktop_automation"`, `confidence = 0.95`.
5. `SecurityManager` calls `classify_action_risk("organize_directory")` $\rightarrow$ Tier 1 (Autonomous Permitted).
6. Planner dispatches command to `ComputerAgent.organize_directory("Downloads")`.
7. `ComputerAgent` scans extensions, moves files into subfolders, logs action to the user's local audit history, and returns JSON summary.

### Walkthrough B: Multi-Step DAG Workflow Execution Path

1. User inputs compound goal: `"Summarize research paper and email draft to advisor"`.
2. `MasterPlanner` calls `TaskDAGEngine.is_multi_step_goal()` $\rightarrow$ Returns `True`.
3. `TaskDAGEngine.parse_command_to_dag()` splits prompt into 2 ordered `TaskNode` steps:
   * **Node 1**: `DocumentAgent.summarize_document("research_paper.pdf")`
   * **Node 2**: `CommunicationAgent.send_email(target="advisor@university.edu", body=Node_1.result)`
4. Step 1 executes autonomously (Tier 1). Output summary captured in `Node_1.result`.
5. Step 2 requires Tier-2 security approval. `TaskETARegressor` predicts ETA (e.g. `8.2s`). Security prompt displayed. Upon approval (`user_approved=True`), email draft dispatched.

---

## 3. REST API Endpoint Reference

| Method | Endpoint | Description | Request Body |
|---|---|---|---|
| `GET` | `/health` | Server health check & active agents | None |
| `GET` | `/app` | Serves the interactive 3D Web UI | None |
| `POST` | `/agent/execute` | Master Multi-Agent Planner execution | `{"command": str, "user_approved": bool}` |
| `POST` | `/agent/computer/organize` | Organize files by extension | `{"directory": str}` |
| `POST` | `/agent/document/summarize` | Summarize document/text snippet | `{"filepath_or_text": str}` |
| `POST` | `/agent/browser/search` | Execute live web search | `{"query": str}` |
| `POST` | `/agent/memory/remember` | Store fact into SQLite memory | `{"key": str, "value": str, "topic": str}` |
