# Project M.O.N.D.A.Y. — Master Reference Manual & Technical Blueprint

**Project Title**: M.O.N.D.A.Y. (Modular Operational Neural Desktop Assistant for You)  
**Course**: 24CSE0316 — Artificial Intelligence & Machine Learning  
**Author / Team**: Siddhant Bhatia, Sambhav Sehgal, Samarth Sharma, Shivansh Chandel  
**Document Purpose**: Single Source of Truth & Ultimate Technical Reference Manual  

---

## Table of Contents

1. [Executive Summary & System Purpose](#1-executive-summary--system-purpose)
2. [High-Level Architecture & Technical Philosophy](#2-high-level-architecture--technical-philosophy)
3. [Folder Hierarchy & Complete File Directory](#3-folder-hierarchy--complete-file-directory)
4. [File-by-File & Symbol-by-Symbol Catalog](#4-file-by-file--symbol-by-symbol-catalog)
5. [End-to-End System Execution Flow & Data Pipeline](#5-end-to-end-system-execution-flow--data-pipeline)
6. [Classical ML & Reinforcement Learning Suite (2.1 – 2.6)](#6-classical-ml--reinforcement-learning-suite-21--26)
7. [Multi-Agent Subsystem & Core Engine Mechanics](#7-multi-agent-subsystem--core-engine-mechanics)
8. [Security Tiers, Risk Evaluator & Human-in-the-Loop Gating](#8-security-tiers-risk-evaluator--human-in-the-loop-gating)
9. [REST API Specification & Schema Reference](#9-rest-api-specification--schema-reference)
10. [Configuration, Environment Variables & Data Storage](#10-configuration-environment-variables--data-storage)
11. [Current Status, Limitations & Technical Debt](#11-current-status-limitations--technical-debt)
12. [Troubleshooting, Common Debugging & FAQs](#12-troubleshooting-common-debugging--faqs)
13. [Technical Glossary](#13-technical-glossary)

---

## 1. Executive Summary & System Purpose

**Project M.O.N.D.A.Y.** is an intelligent, multi-modal autonomous desktop assistant built to automate complex user workflows, route natural language goals, predict task completion delays, and interact seamlessly with OS desktop applications, web APIs, document intelligence, and local speech interfaces.

### The Problem M.O.N.D.A.Y. Solves
Modern computer users lose hours daily performing repetitive, multi-step tasks across fragmented desktop software (e.g. searching notes, summarizing PDFs, staging emails, executing git workflows, organizing Downloads folders). Existing voice assistants (Siri/Cortana) are rigid and rule-bound, while raw Large Language Models (LLMs) are slow, expensive, and lack local desktop execution capabilities.

M.O.N.D.A.Y. solves this by deploying a **hybrid intelligence architecture**:
1. Fast classical machine learning models (TF-IDF, Scikit-Learn) handle command classification and execution delay prediction in under 5 milliseconds.
2. An online Reinforcement Learning Bandit continuously optimizes tool routing.
3. A dynamic Directed Acyclic Graph (DAG) engine resolves multi-step compound requests into sequential agent tasks.
4. A 2-tiered risk security engine protects user data by gating destructive or irreversible actions behind explicit, ETA-predictive user confirmation.

---

## 2. High-Level Architecture & Technical Philosophy

M.O.N.D.A.Y. is built around a five-layer decoupled pipeline:

```mermaid
graph TD
    A[User Input: Web UI / CLI / Speech] --> B[Fast TF-IDF Intent Classifier - Component 2.1]
    B -->|High Confidence >= 70%| C[RL Bandit Router - Component 2.5]
    B -->|Low Confidence < 70%| D[Master Planner LLM Fallback]
    D --> C
    C --> E[Security Risk Evaluator & Tier Checker]
    E -->|Tier 1: Low-Risk| F[Task DAG Resolution Engine]
    E -->|Tier 2: High-Risk| G[Polynomial ETA Predictor - Component 2.2]
    G --> H{User Approval Dialog}
    H -->|Approved| F
    H -->|Rejected| I[Abort Task & Penalize RL Router]
    F --> J[Specialized Multi-Agent Subsystem]
    J --> K[Computer Agent]
    J --> L[Document Agent]
    J --> M[Browser Agent]
    J --> N[Comms Agent]
    J --> O[Memory Agent / Clustering - Component 2.3]
    J --> P[Habit Agent / Assoc Mining - Component 2.4]
```

---

## 3. Folder Hierarchy & Complete File Directory

```text
M.O.N.D.A.Y/
├── .github/workflows/ci.yml   # GitHub Actions automated test & matrix pipeline
├── agents/                    # 11 Specialized Worker Agent modules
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
├── api/                       # REST Backend Server
│   ├── __init__.py
│   └── main.py                # FastAPI routes, CORS, lifespan loader
├── assets/                    # Static brand assets & audio voice profile files
├── common/                    # Shared preprocessing, metric reporters, and IO
│   ├── io.py
│   ├── metrics.py
│   └── preprocessing.py
├── core/                      # Core orchestrator and DAG resolution engine
│   ├── autonomy.py
│   ├── config.py
│   ├── planner.py
│   ├── security.py
│   ├── task_dag_engine.py
│   └── tool_registry.py
├── data/                      # Persistent storage, action logs, synthetic datasets
│   ├── action_history.json
│   ├── plugins/
│   └── synthetic/
├── datagen/                   # Synthetic data generators for cold-start training
│   ├── action_logs.py
│   ├── commands.py
│   ├── config.py
│   └── generate.py
├── docs/                      # Private comprehensive documentation suite
├── ml/                        # Classical ML & RL modules (2.1 to 2.6)
│   ├── association_rules.py
│   ├── intent_classifier.py
│   ├── memory_clustering.py
│   ├── rl_router.py
│   ├── task_eta_regression.py
│   ├── voice_cloner.py
│   └── xai_explainer.py
├── models/                    # Saved joblib pre-trained model weights
├── notebooks/                 # 6 Jupyter evaluation notebooks (2.1 to 2.6)
├── reports/                   # Academic figures, CSVs, and CLO synthesis report
│   ├── ACADEMIC_CLO_SYNTHESIS.md
│   ├── figures/
│   └── generate_all_evidence.py
├── tests/                     # Automated unittest suite (test_core, test_ml, test_api, test_harness)
├── ui/                        # Living 3D Web UI frontend dashboard (index.html)
├── app.py                     # CLI Interactive Terminal launcher
├── cli.py                     # Command line argument parser
├── harness.py                 # Unified system integration benchmark harness
├── pyproject.toml             # Build metadata & ruff/coverage settings
├── pytest.ini                 # Pytest configuration
└── requirements.txt           # Python dependency manifest
```

---

## 4. File-by-File & Symbol-by-Symbol Catalog

### `core/planner.py`
* **Purpose**: Central orchestrator (`MasterPlanner`).
* **Responsibilities**: Receives raw commands, calls Intent Classifier (2.1), invokes RL Router (2.5), enforces security validation, delegates to `TaskDAGEngine`, and dispatches to target worker agents.
* **Key Symbols**:
  * `MasterPlanner`: Main class initialized at FastAPI server startup.
  * `MasterPlanner.process_command(command: str, user_approved: bool = False)`: Primary execution entry point.

### `core/security.py`
* **Purpose**: Security classification and risk-gating.
* **Key Symbols**:
  * `classify_action_risk(action_name: str) -> (tier: int, description: str)`: Categorizes actions into Tier 1 (autonomous) or Tier 2 (high-risk requiring 1-click prompt).
  * `evaluate_action_permission(...)`: Evaluates permission, calling Component 2.2 to compute ETA for approval prompts.

### `ml/intent_classifier.py` (Component 2.1)
* **Purpose**: Fast TF-IDF intent classification.
* **Key Symbols**:
  * `build_synthetic_dataset(samples_per_class: int)`: Generates 6-intent dataset with filler words and label noise.
  * `predict_intent(pipeline, command_text)`: Returns `(intent: str, confidence: float, fallback_required: bool)`.

### `ml/task_eta_regression.py` (Component 2.2)
* **Purpose**: Predictive task ETA regression.
* **Key Symbols**:
  * `engineer_features(df)`: One-hot encodes task/agent categoricals, constructs $sin/cos$ cyclic hour features.
  * `train_polynomial(X_train, X_test, y_train, y_test, degree=2)`: Fits degree-2 Polynomial Regression pipeline.

---

## 5. End-to-End System Execution Flow & Data Pipeline

1. **User Interface Input**: User submits a command via the 3D Web Dashboard (`ui/index.html`), CLI terminal (`app.py`), or REST API endpoint (`/agent/execute`).
2. **Intent Classification**: `ml/intent_classifier.py` runs TF-IDF vectorization and classifies intent.
3. **Bandit Strategy Selection**: `ml/rl_router.py` selects a routing strategy (`direct_dispatch`, `planner_routed`, `hybrid_check`, `clarify_user`).
4. **Security Risk Check**: `core/security.py` evaluates action safety. If Tier 2, `ml/task_eta_regression.py` computes estimated runtime before user confirmation.
5. **DAG Resolution & Agent Dispatch**: `core/task_dag_engine.py` builds the execution graph and dispatches steps to specialized `agents/*.py`.
6. **Output & Audit Logging**: Result returned to UI/API, logged to the user's local audit history, and fed back to update RL Bandit Q-values.

---

## 6. Classical ML & Reinforcement Learning Suite (2.1 – 2.6)

| Component | Course Topic | Algorithm / Architecture | Metric / Artifact |
|---|---|---|---|
| **2.1 Intent Classifier** | Classification (CLO04) | TF-IDF + Logistic Regression | Confusion Matrix, Macro-F1 (CSV + PNG) |
| **2.2 Task ETA Regression** | Regression (CLO03) | Polynomial Regression (deg=2) | MAE, MSE, RMSE, R² (CSV + PNG) |
| **2.3 Memory Clustering** | Unsupervised (CLO04) | K-Means ($k=7$) + PCA | Silhouette Score, 2D PCA Scatter Plot |
| **2.4 Association Mining** | Pattern Mining (CLO05) | Apriori vs FP-Growth | Support, Confidence, Lift (Top 10 CSV) |
| **2.5 RL Router** | Reinforcement Learning (CLO05) | $\epsilon$-Greedy Multi-Armed Bandit | Cumulative Reward & Regret Curves |
| **2.6 XAI Explainer** | Beyond-Syllabus (CLO02/06) | SHAP Feature Explanations | SHAP Summary Bar Charts |

---

## 7. Multi-Agent Subsystem & Core Engine Mechanics

M.O.N.D.A.Y. features **11 specialized worker agents**:
* `ComputerAgent`: Manages local files, organizes folders by extension, captures screenshots, monitors system health.
* `DocumentAgent`: Summarizes text and PDF documents using TF-IDF sentence scoring algorithms.
* `BrowserAgent`: Performs automated web searches, extracts page titles, scrapes text.
* `CommsAgent`: Drafts emails, stages JSON messages, dispatches notifications.
* `MemoryAgent`: Manages SQLite database fact storage and recall.
* `HabitAgent`: Identifies workflow routines from Component 2.4 rules.
* `VoiceAgent`: Synthesizes speech audio responses.
* `CoderAgent`, `VisionAgent`, `AudioSummarizerAgent`, `PublicAPIAgent`: Specialized domain workers.

---

## 8. Security Tiers, Risk Evaluator & Human-in-the-Loop Gating

M.O.N.D.A.Y. implements a **strict 2-tier security boundary**:
* **Tier 1 (Autonomous)**: Read-only, non-destructive actions (`search_memory`, `web_search`, `read_file`, `take_screenshot`).
* **Tier 2 (Gated)**: Destructive or external actions (`delete_file`, `send_email`, `execute_shell`). Gated behind an explicit user confirmation dialog displaying the predicted ETA from Component 2.2.

---

## 9. REST API Specification & Schema Reference

### Key Endpoints (`api/main.py`)
* `GET /health`: Health status & active agents listing.
* `GET /app`: Serves 3D Canvas Web GUI (`ui/index.html`).
* `POST /agent/execute`: Master Planner command execution (`{"command": str, "user_approved": bool}`).
* `POST /agent/computer/organize`: Folder file organizer by extension (`{"directory": str}`).
* `POST /agent/document/summarize`: TF-IDF document text summarizer (`{"filepath_or_text": str}`).
* `POST /agent/memory/remember`: Persistent SQLite memory fact storage (`{"key": str, "value": str}`).

---

## 10. Configuration, Environment Variables & Data Storage

* `core/config.py`: Root paths, database file locations, default security settings.
* `.env.example`: Template for Google Cloud OAuth credentials and API keys.
* The user's local application data folder stores the SQLite database for memory facts.
* The user's local application data folder stores the audit log of executed actions.

---

## 11. Current Status, Limitations & Technical Debt

* **Current Implementation Status**: 100% complete across core engines, ML modules, test suites, and CI/CD.
* **Limitations**: Relies on synthetic cold-start data (`datagen/`) for initial ML training; single-node SQLite database for memory storage.
* **Planned Improvements**: Transition to continuous online learning from user feedback and ChromaDB dense vector embedding storage.

---

## 12. Troubleshooting, Common Debugging & FAQs

### Q: Why does `python -m unittest` fail with ModuleNotFoundError?
**A**: Ensure your virtual environment is active and project root is in `PYTHONPATH`.

### Q: How do I retrain the ML model weights?
**A**: Delete the target `.joblib` file in `models/` and re-run the corresponding script in `ml/`.

---

## 13. Technical Glossary

* **DAG (Directed Acyclic Graph)**: A directed graph with no topological cycles used for multi-step task ordering.
* **TF-IDF**: Term Frequency-Inverse Document Frequency text feature extraction method.
* **$\epsilon$-Greedy Bandit**: A reinforcement learning algorithm balancing random exploration with greedy exploitation.
* **SHAP**: SHapley Additive exPlanations technique for computing game-theoretic feature importances.
