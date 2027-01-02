# Architecture Blueprint — System Design & Vision

**Project M.O.N.D.A.Y.** is engineered as a hybrid AI desktop automation framework combining classical machine learning pipelines, unsupervised pattern mining, online reinforcement learning, and a multi-agent task execution graph.

---

## 1. System Architecture Overview

The system architecture follows a layered pipeline design:

```
[ Natural Language Goal / Voice Input ]
                 │
                 ▼
[ Component 2.1: TF-IDF Intent Classifier ] ──(Low Confidence < 70%)──► [ Planner Fallback ]
                 │                                                            │
       (High Confidence ≥ 70%)                                                │
                 │                                                            │
                 ▼                                                            ▼
[ Component 2.5: RL Multi-Armed Bandit Router ] ◄─────────────────────────────┘
                 │
      (Selects Routing Strategy)
                 │
                 ▼
[ Core Security Manager & Risk Evaluator ]
                 │
   ┌─────────────┴─────────────┐
   ▼                           ▼
[ Tier 1: Low-Risk ]     [ Tier 2: High-Risk ] ──► [ Component 2.2: Task ETA Regressor ]
(Autonomous Run)         (User Prompt Required)                 │
   │                           │                        (Predicts Execution Delay)
   │                     (User Approves)                        │
   └─────────────┬─────────────┘◄───────────────────────────────┘
                 │
                 ▼
[ Task DAG Engine (Topological Task Resolver) ]
                 │
                 ├──► [ Agent 1: ComputerAgent (OS File System) ]
                 ├──► [ Agent 2: DocumentAgent (TF-IDF Summarizer) ]
                 ├──► [ Agent 3: BrowserAgent (Web Scraping & Search) ]
                 ├──► [ Agent 4: CommunicationAgent (Email/Slack) ]
                 ├──► [ Agent 5: MemoryAgent (SQLite Vector Store / Component 2.3) ]
                 ├──► [ Agent 6: HabitAgent (Association Mining / Component 2.4) ]
                 └──► [ Agent 7-11: Voice, Coder, Vision, Audio, PublicAPI ]
```

---

## 2. Key Architectural Components

### 2.1 Intent Classifier Pipeline (Component 2.1)
* **Goal**: Bypasses slow/expensive LLM calls for common commands.
* **Pipeline**: Text cleaning $\rightarrow$ TF-IDF (unigrams + bigrams) $\rightarrow$ Logistic Regression classifier.
* **Classes**: `document_intel`, `communication`, `browser`, `desktop_automation`, `memory_query`, `chitchat`, `unclear`.

### 2.2 Task ETA Regression Engine (Component 2.2)
* **Goal**: Predicts task completion time in seconds before Tier-2 user confirmation prompts.
* **Model**: Polynomial Regression (degree 2) over task type, step count, agent involved, and cyclic time-of-day ($sin/cos$).

### 2.3 Memory Clustering Engine (Component 2.3)
* **Goal**: Groups stored memories into 7 semantic topic clusters for fast retrieval and proactive suggestions.
* **Algorithms**: K-Means ($k=7$) + 2D Principal Component Analysis (PCA) reduction.

### 2.4 Association Rule Mining Engine (Component 2.4)
* **Goal**: Mines user desktop session transaction logs to discover repetitive action sequences for one-click macro automation.
* **Algorithms**: Apriori vs FP-Growth algorithms calculating Support, Confidence, and Lift.

### 2.5 Reinforcement Learning Bandit Router (Component 2.5)
* **Goal**: Online routing policy optimization under task ambiguity.
* **Model**: $\epsilon$-Greedy Multi-Armed Bandit updating Q-values over 4 routing strategies: `direct_dispatch`, `planner_routed`, `hybrid_check`, `clarify_user`.

---

## 3. Security & Safety Architecture

* **Tier 1 (Reversible / Low-Risk)**:
  * Operations: File reading, web searching, screenshot capture, memory query, folder organizing.
  * Policy: Executed autonomously without user prompt.
* **Tier 2 (Irreversible / High-Risk)**:
  * Operations: File deletion, file overwriting, email sending, shell execution, settings mutation.
  * Policy: Gated behind an explicit approval dialog displaying predicted ETA.

---

## 4. Architectural Inter-Module Dependency Map

```
api/main.py (REST API Layer)
   │
   ├──► core/planner.py (MasterPlanner Orchestrator)
   │       │
   │       ├──► ml/intent_classifier.py (Intent Router)
   │       ├──► ml/rl_router.py (Routing Strategy Optimizer)
   │       ├──► core/security.py (Risk Tier & Permission Evaluator)
   │       ├──► core/task_dag_engine.py (Multi-Step Execution Graph)
   │       │       │
   │       │       └──► agents/*.py (11 Specialized Worker Agents)
   │       │
   │       └──► ml/task_eta_regression.py (Execution Delay Predictor)
   │
   ├──► ml/memory_clustering.py (Memory Topic Grouping)
   └──► ml/association_rules.py (Workflow Recommendation)
```
