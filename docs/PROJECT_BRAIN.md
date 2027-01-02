# Project Brain — Internal Reasoning, Logic & Development Conventions

This document captures the internal reasoning, execution loops, conventions, and architectural philosophy governing **Project M.O.N.D.A.Y.**

---

## 1. Core Philosophy: Lightweight Classical ML over Heavy LLM Dependency

A central principle of M.O.N.D.A.Y. is **computational efficiency and predictable execution**. Rather than passing every single user command to a 70B parameter LLM:
1. **Classical TF-IDF Classifier (2.1)** handles obvious, high-frequency commands in < 5 milliseconds.
2. **Multi-Armed Bandit (2.5)** dynamically learns when to direct-dispatch vs when to invoke the multi-step LLM planner.
3. **Polynomial Regressor (2.2)** estimates exact runtime BEFORE asking the user for Tier-2 confirmation.

---

## 2. Master Command Processing Reasoning Loop

When a user submits a natural language command to M.O.N.D.A.Y., the system follows this decision tree:

```text
1. Command Input Received
   ↓
2. Classify Intent via Component 2.1 (IntentClassifier)
   ├─ If confidence >= 0.70 → Intent identified (e.g. 'desktop_automation')
   └─ If confidence < 0.70  → Intent set to 'unclear' (forces Planner fallback)
   ↓
3. Select Routing Strategy via Component 2.5 (RLRouter Bandit)
   ├─ Option A: 'direct_dispatch' → Skip LLM, send command directly to specialized agent
   ├─ Option B: 'planner_routed' → Invoke MasterPlanner for DAG decomposition
   ├─ Option C: 'hybrid_check'    → Evaluate fast local heuristic before escalating
   └─ Option D: 'clarify_user'    → Request clarification
   ↓
4. Evaluate Security Risk via core/security.py
   ├─ Tier 1 (Low-Risk)  → Execute immediately
   └─ Tier 2 (High-Risk) → Predict ETA via Component 2.2; prompt user for confirmation
   ↓
5. Execute Task Node(s) via core/task_dag_engine.py
   ↓
6. Update Action History & Log Execution Outcome to SQLite / Memory
   ↓
7. Update RL Router Bandit Reward (+1 for success, -1 for rejection)
```

---

## 3. Development Conventions & Standards

### 3.1 Code Style & Formatting
* **Python Target**: Python 3.11+ syntax with type annotations (`from __future__ import annotations`).
* **Console Output**: All terminal logging uses `rich.console.Console` with color-coded status badges:
  * `[bold green]` for successful completions / predictions
  * `[bold gold1]` for section rules and titles
  * `[red]` or `[yellow]` for warnings and security gating

### 3.2 Error Handling & Fallbacks
* ML models must NEVER crash the API or CLI if pre-trained joblib weights are missing.
* Each ML module implements a `get_trained_*()` factory function that checks if `.joblib` exists in `models/`; if missing, it fits a model on-the-fly, saves the weight, and returns the pipeline.

### 3.3 File System Safety Boundaries
* All file modifications or staging operations are strictly scoped within the workspace root.
* No system modification is permitted outside the user's workspace without explicit Tier-2 permission.
