# Development Setup, Maintenance Guide & Refactoring Roadmap

This guide provides setup instructions, coding conventions, testing guidelines, security best practices, and performance optimization targets for maintaining and extending **Project M.O.N.D.A.Y.**

---

## 1. Local Development Setup

### 1.1 Prerequisites
* **Python**: Version 3.11 or higher.
* **Git**: Installed and configured.

### 1.2 Installation Steps
```bash
# 1. Clone workspace repository
git clone https://github.com/sambhav-007/M.O.N.D.A.Y.git
cd M.O.N.D.A.Y

# 2. Checkout feature branch
git checkout siddhantbranch

# 3. Create virtual environment
python -m venv venv
# On Windows PowerShell:
.\venv\Scripts\Activate.ps1
# On Linux/macOS:
source venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt
```

---

## 2. Running & Testing the System

### 2.1 Launching the Applications
* **FastAPI Backend Server**:
  ```bash
  uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
  ```
  Open web interface at `http://localhost:8000/app` or REST docs at `http://localhost:8000/docs`.

* **CLI Interactive Terminal**:
  ```bash
  python app.py
  ```

* **Unified System Integration Benchmark**:
  ```bash
  python harness.py
  ```

### 2.2 Running Test Suite & Evidence Exporter
* **Unit & Integration Tests**:
  ```bash
  python -m unittest discover -s tests -v
  ```
* **Academic Evidence Generator**:
  ```bash
  python reports/generate_all_evidence.py
  ```

---

## 3. Maintenance Guide for Future Developers

### 3.1 Adding a New Specialized Agent
1. Create `agents/new_feature_agent.py`.
2. Implement class `NewFeatureAgent` with clear, isolated methods.
3. Register tools in `core/tool_registry.py` under `ToolRegistry`.
4. Add reference in `MasterPlanner` (`core/planner.py`).
5. Add unit test in `tests/test_core.py`.

### 3.2 Updating Machine Learning Models
* When retraining a model, delete the corresponding `.joblib` file in `models/` (e.g. `models/intent_classifier.joblib`).
* Run `python -m ml.intent_classifier` to regenerate the model weights and verify metrics.

---

## 4. Refactoring & Optimization Suggestions

1. **Vector Store Integration**:
   * Replace in-memory array cosine comparisons in `agents/memory_agent.py` with ChromaDB / FAISS for sub-millisecond retrieval scaling.

2. **Async Execution Pool**:
   * Refactor agent tool execution inside `TaskDAGEngine` to use Python `asyncio` for non-blocking parallel HTTP and web-scraping calls.

3. **Security Audit Trails**:
   * Add HMAC SHA-256 cryptographic signatures to `data/action_history.json` entries to prevent tampering with action audit logs.
