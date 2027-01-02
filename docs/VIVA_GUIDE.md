# Project M.O.N.D.A.Y. — Viva, Exam & Stakeholder Presentation Guide

**Course**: 24CSE0316 — Artificial Intelligence & Machine Learning  
**Project**: M.O.N.D.A.Y. (Modular Operational Neural Desktop Assistant for You)  
**Target Audience**: Viva Examiners, Project Reviewers, Stakeholders, Students, and Non-Technical Evaluators  

---

## 1. Plain-English Executive Summary & Real-World Analogy

### What is M.O.N.D.A.Y.?
Think of **M.O.N.D.A.Y.** as a smart, highly efficient **chief executive assistant** sitting on your desktop computer.

When an executive asks their human assistant, *"Summarize this document and draft an email to the board,"* the assistant doesn't ponder for minutes or ask silly questions. They instantly recognize the task, break it down step-by-step, check if sending the email requires permission, estimate how long it will take, execute the tasks using the right tools, and ask for final sign-off before hitting "Send".

**M.O.N.D.A.Y. does exactly this for your computer.**
* It listens to natural commands (typed or spoken).
* It uses fast classical Machine Learning to understand your intent in milliseconds.
* It breaks multi-step requests into an ordered plan (DAG).
* It checks security safety rules (Tier 1 vs Tier 2) and predicts runtime before asking for your approval on risky actions.
* It coordinates 11 specialized "worker agents" (browser, file manager, document summarizer, email drafter, memory store) to get the job done automatically.

---

## 2. System Architecture & Workflow Visual Diagrams

### 2.1 Complete Flowchart: Request to Execution

```mermaid
flowchart TD
    Start([User Input Command]) --> Intent[TF-IDF Intent Classifier 2.1]
    Intent --> ConfCheck{Confidence >= 70%?}
    ConfCheck -- Yes --> Bandit[RL Router Bandit 2.5]
    ConfCheck -- No --> LLM[Master Planner Fallback]
    LLM --> Bandit
    Bandit --> Strategy{Selected Routing Strategy}
    Strategy -- Direct Dispatch --> RiskCheck
    Strategy -- Planner Routed --> DAG[Task DAG Engine]
    DAG --> RiskCheck[Security Manager Risk Check]
    RiskCheck --> TierCheck{Action Risk Tier?}
    TierCheck -- Tier 1 Low-Risk --> Execute[Execute Worker Agent]
    TierCheck -- Tier 2 High-Risk --> ETA[Polynomial ETA Regressor 2.2]
    ETA --> Prompt[User Approval Dialog + ETA Prompt]
    Prompt --> UserChoice{User Approved?}
    UserChoice -- Yes --> Execute
    UserChoice -- No --> Abort[Abort Execution & Update Bandit Penalty]
    Execute --> Log[Log Action & Update Memory 2.3/2.4]
    Log --> Finish([Output Result to User])
```

### 2.2 Sequence Diagram: Tier-2 Gated Execution

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant API as FastAPI REST Server
    participant Planner as Master Planner
    participant Sec as Security Manager
    participant ETA as ETA Regressor (2.2)
    participant Agent as Worker Agent (e.g. CommsAgent)

    User->>API: POST /agent/execute ("send email to boss", user_approved=false)
    API->>Planner: process_command()
    Planner->>Sec: classify_action_risk("send_email")
    Sec-->>Planner: Tier 2 (High-Risk / Irreversible)
    Planner->>ETA: predict_eta(task_type, agent, step_count)
    ETA-->>Planner: Estimated ETA = 8.2 seconds
    Planner-->>API: Return Gated Approval Prompt ("Est. 8.2s - Approve?")
    API-->>User: Display Approval Dialog
    User->>API: POST /agent/execute ("send email to boss", user_approved=true)
    API->>Planner: process_command(user_approved=true)
    Planner->>Agent: execute_send_email()
    Agent-->>Planner: Email Sent Successfully
    Planner-->>API: Task Completed Summary
    API-->>User: Output Confirmation & Execution Log
```

---

## 3. Why These Technologies Were Selected (Architectural Rationale)

| Technology | Alternative Considered | Why We Chose This Technology |
|---|---|---|
| **TF-IDF + Logistic Regression (2.1)** | Deep Transformer LLM (BERT/GPT-4) | Runs in < 5ms locally on CPU without API latency or external API costs. |
| **Polynomial Regression (2.2)** | Simple Linear Regression | Step count penalties scale non-linearly ($step^2$), making degree-2 polynomial regression significantly more accurate. |
| **K-Means + PCA (2.3)** | Hierarchical Agglomerative only | K-Means scales efficiently to thousands of document vectors while PCA allows intuitive 2D cluster visualization. |
| **FP-Growth (2.4)** | Standard Apriori | FP-Growth avoids candidate generation overhead, running up to 10x faster on large transaction action logs. |
| **$\epsilon$-Greedy Bandit (2.5)** | Deep Q-Learning (DQN) | Light-weight, right-sized online reinforcement learning model for real-time routing adaptation without heavy neural network training. |

---

## 4. Critical Code Walkthroughs (Line-by-Line Explanations)

### Section 4.1: Security Risk Classification (`core/security.py`)

```python
TIER_1_ACTIONS = {"read_file", "take_screenshot", "web_search", "query_memory", "organize_directory"}
TIER_2_ACTIONS = {"delete_file", "overwrite_file", "send_email", "execute_shell", "modify_system_settings"}

def classify_action_risk(action_name: str) -> Tuple[int, str]:
    clean_action = action_name.lower().strip()
    if clean_action in TIER_2_ACTIONS or "delete" in clean_action or "send" in clean_action:
        return 2, "High-Risk / Irreversible — User Approval Required"
    return 1, "Low-Risk / Reversible — Autonomous Execution Permitted"
```
* **Line 1–2**: Defines explicit sets for Tier 1 (read-only / safe) vs Tier 2 (modifying / high-risk) actions.
* **Line 4–8**: Normalizes action string input and checks if action contains high-risk keywords (`delete`, `send`). If match, returns `Tier 2`, enforcing human-in-the-loop confirmation.

---

### Section 4.2: Feature Engineering for ETA Regression (`ml/task_eta_regression.py`)

```python
def engineer_features(df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    task_cat = pd.Categorical(df["task_type"], categories=TASK_TYPES)
    agent_cat = pd.Categorical(df["agent_involved"], categories=AGENTS)
    task_dummies = pd.get_dummies(task_cat, prefix="task")
    agent_dummies = pd.get_dummies(agent_cat, prefix="agent")

    tod_sin = np.sin(2 * np.pi * df["time_of_day_h"] / 24)
    tod_cos = np.cos(2 * np.pi * df["time_of_day_h"] / 24)
```
* **Line 2–5**: Uses `pd.Categorical` with explicit fixed categories so `get_dummies()` ALWAYS outputs 11 categorical columns (6 task types + 5 agents), preventing dimension mismatch errors during live single-sample inference.
* **Line 7–8**: Converts 24-hour time into cyclic $sin/cos$ features so hour 23:59 and 00:01 are recognized as close in time.

---

## 5. Course Learning Outcome (CLO) Viva Questions & Model Answers

### Question 1: How does your system satisfy CLO03 (Regression & Feature Engineering)?
* **Answer**: "Component 2.2 implements Task ETA Regression. We engineered cyclic $sin/cos$ time-of-day features, one-hot encoded task and agent categories, and normalized step counts. We formally compared Simple Linear, Multiple Linear, and Polynomial Regression (degree 2). Polynomial Regression performed best because task execution delay grows non-linearly with step count interactions."

### Question 2: Why did you use an $\epsilon$-Greedy Bandit instead of Deep Q-Learning for Component 2.5 (CLO05)?
* **Answer**: "An $\epsilon$-Greedy Multi-Armed Bandit is the optimal, right-sized reinforcement learning model for online routing selection. Deep Q-Learning requires massive state-space sampling and high memory overhead, whereas an $\epsilon$-Greedy Bandit updates Q-values incrementally in real-time with negligible CPU latency."

### Question 3: How does M.O.N.D.A.Y. address ethical AI considerations (CLO01)?
* **Answer**: "Ethical safety is enforced through a 2-tiered risk architecture in `core/security.py`. Low-risk actions run autonomously, but destructive or irreversible actions (like sending emails or deleting files) require 1-click user confirmation with predicted execution delays. Furthermore, local memory databases and OAuth secrets are strictly kept on the user's local machine."

---

## 6. Glossary of Plain-English Technical Terms

* **Intent Classification**: Using text processing to figure out what a user wants to do (e.g. distinguish between searching the web vs drafting an email).
* **Polynomial Regression**: A machine learning technique that fits curved lines instead of straight lines to capture non-linear relationships.
* **Multi-Armed Bandit**: A reinforcement learning approach named after slot machines, where an agent tries different choices to find which option yields the highest reward over time.
* **Topological Sort**: Ordering tasks in a graph so that dependent step 1 always completes before step 2 starts.
