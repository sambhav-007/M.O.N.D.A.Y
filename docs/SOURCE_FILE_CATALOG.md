# Source File Catalog & Symbol Reference

This document provides a catalog of every source file in **Project M.O.N.D.A.Y.**, describing its purpose, responsibilities, inter-module interactions, and primary symbols.

---

## 1. Core Subsystem (`core/`)

* [`core/__init__.py`](../core/__init__.py): Package initializer for core module.
* [`core/config.py`](../core/config.py): Configuration constants, file system paths, model artifact locations, default security flags.
* [`core/security.py`](../core/security.py): Security Tier classification (`classify_action_risk`), permission evaluator (`evaluate_action_permission`), action history logger.
* [`core/tool_registry.py`](../core/tool_registry.py): `ToolRegistry` class managing registered tool functions across specialized agents.
* [`core/planner.py`](../core/planner.py): `MasterPlanner` class orchestrating command decomposition, Intent Classifier, RL Router, and agent dispatch.
* [`core/multi_step.py`](../core/multi_step.py): Splits supported compound commands and runs their steps in sequence, stopping at approval or failure.
* [`core/autonomy.py`](../core/autonomy.py): `AutonomyDaemon` background monitoring daemon.

---

## 2. Machine Learning Subsystem (`ml/`)

* [`ml/intent_classifier.py`](../ml/intent_classifier.py): Component 2.1 Intent Classifier. Functions: `build_synthetic_dataset()`, `build_pipelines()`, `predict_intent()`, `get_trained_classifier()`.
* [`ml/task_eta_regression.py`](../ml/task_eta_regression.py): Component 2.2 Task ETA Regression. Functions: `generate_action_log()`, `engineer_features()`, `train_polynomial()`, `get_trained_regressor()`.
* [`ml/memory_clustering.py`](../ml/memory_clustering.py): Component 2.3 Memory Clustering. Functions: `generate_memory_embeddings()`, `N_TOPICS`.
* [`ml/association_rules.py`](../ml/association_rules.py): Component 2.4 Association Rules. Functions: `generate_session_log()`, `encode_transactions()`, `run_apriori()`, `run_fpgrowth()`.
* [`ml/rl_router.py`](../ml/rl_router.py): Component 2.5 RL Router. Class: `EpsilonGreedyBandit`. Function: `simulate_reward()`.
* [`ml/voice_cloner.py`](../ml/voice_cloner.py): Voice acoustic profile cloning module.
* [`ml/xai_explainer.py`](../ml/xai_explainer.py): Component 2.6 SHAP Explainable AI module.

---

## 3. Specialized Multi-Agent Subsystem (`agents/`)

* [`agents/computer_agent.py`](../agents/computer_agent.py): Desktop OS file organization, screenshot capture, hardware health monitor.
* [`agents/document_agent.py`](../agents/document_agent.py): Document TF-IDF sentence summarizer and text extraction.
* [`agents/browser_agent.py`](../agents/browser_agent.py): Web searching, scraping, and URL extraction.
* [`agents/comms_agent.py`](../agents/comms_agent.py): Email and message staging/dispatch.
* [`agents/memory_agent.py`](../agents/memory_agent.py): Persistent SQLite memory matrix manager.
* [`agents/habit_agent.py`](../agents/habit_agent.py): Association rule automation macro manager.
* [`agents/voice_agent.py`](../agents/voice_agent.py): Voice synthesis and audio waveform generator.

---

## 4. API & Application Entry Points

* [`api/main.py`](../api/main.py): FastAPI web server exposing `/agent/execute`, `/health`, `/app`, `/agent/computer/*`, etc.
* [`app.py`](../app.py): Desktop application launcher.
* [`cli.py`](../cli.py): Command-line client.
* [`harness.py`](../harness.py): Unified single-command integration benchmark script.

---

## 5. Shared Utilities (`common/`)

* [`common/preprocessing.py`](../common/preprocessing.py): Text sanitization and TF-IDF vectorizer factory (`build_vectorizer`).
* [`common/metrics.py`](../common/metrics.py): Classification and regression metric reporters.
* [`common/io.py`](../common/io.py): Dataset path helpers and JSON IO loaders.
