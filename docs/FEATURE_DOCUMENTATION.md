# Feature Documentation & Deep Mechanics Specification

This document provides in-depth technical documentation for every major feature in **Project M.O.N.D.A.Y.**

---

## Feature 1: Fast Intent Classification Routing (Component 2.1)

* **Purpose**: Instantly routes simple text/voice commands to target categories, skipping expensive LLM planner calls.
* **Internal Mechanics**:
  1. Input string is preprocessed (lowercased, punctuation removed).
  2. TF-IDF vectorizer extracts unigrams and bigrams.
  3. Logistic Regression model computes class probability distribution across 7 intent classes.
  4. If `max(probability) >= 0.70`, returns predicted intent; otherwise returns `unclear` (triggering LLM Planner fallback).
* **User Flow**: User types or speaks a command $\rightarrow$ API checks intent $\rightarrow$ Direct agent dispatch if high confidence.
* **Dependencies**: `sklearn.feature_extraction.text.TfidfVectorizer`, `sklearn.linear_model.LogisticRegression`.
* **Edge Cases**: Out-of-vocabulary words default to background filler probabilities without throwing errors.

---

## Feature 2: Predictive Task ETA Estimation & Security Gating (Component 2.2)

* **Purpose**: Estimates task execution time in seconds to inform the user before approving Tier-2 irreversible actions.
* **Internal Mechanics**:
  1. Extracts task metadata: `task_type`, `agent_involved`, `step_count`, `time_of_day_h`.
  2. One-hot encodes task/agent categoricals using fixed categories (`TASK_TYPES`, `AGENTS`).
  3. Computes cyclic time-of-day features: $sin(2\pi \cdot hour / 24)$, $cos(2\pi \cdot hour / 24)$.
  4. Passes feature vector into trained Polynomial Regression (degree 2) pipeline.
  5. Returns predicted ETA in seconds (minimum floor 1.0s).
* **User Flow**: User triggers Tier-2 action (e.g. `delete_file` or `send_email`) $\rightarrow$ Security Manager intercepts $\rightarrow$ Predicts ETA $\rightarrow$ Displays confirmation prompt: `"⚠️ Tier-2 Action: Delete file (Est. 12.5s) - Approve?"`.
* **Dependencies**: `sklearn.preprocessing.PolynomialFeatures`, `sklearn.preprocessing.StandardScaler`.

---

## Feature 3: Semantic Memory Topic Clustering (Component 2.3)

* **Purpose**: Groups stored memories into 7 topic clusters for fast retrieval and proactive suggestions.
* **Internal Mechanics**:
  1. Retrieves document/memory embeddings (64-dimensional vectors).
  2. Standardizes features with `StandardScaler`.
  3. Fits K-Means ($k=7$) model to partition vector space.
  4. Reduces dimensions to 2D via Principal Component Analysis (PCA) for visual scatter plot generation.
* **User Flow**: Memory Agent queries database $\rightarrow$ Clusters memories $\rightarrow$ Surfacing suggestions like `"You have 6 memories regarding Machine Learning Coursework"`.
* **Dependencies**: `sklearn.cluster.KMeans`, `sklearn.decomposition.PCA`.

---

## Feature 4: Repetitive Workflow Association Mining (Component 2.4)

* **Purpose**: Mines frequent itemsets from user desktop action sessions to discover automation macros.
* **Internal Mechanics**:
  1. Encodes transaction baskets into a binary true/false matrix via `TransactionEncoder`.
  2. Evaluates Apriori vs FP-Growth algorithms to discover frequent itemsets (`min_support=0.05`).
  3. Computes association rules (`min_confidence=0.50`, sorted by `lift`).
* **User Flow**: System runs background scan $\rightarrow$ Discovers pattern `{open_vscode, git_status} => {git_commit}` $\rightarrow$ Offers one-click rule automation macro to the user.
* **Dependencies**: `mlxtend.frequent_patterns.fpgrowth`, `mlxtend.frequent_patterns.association_rules`.

---

## Feature 5: Reinforcement Learning Routing Bandit (Component 2.5)

* **Purpose**: Learns optimal agent routing policy under task ambiguity through online trial and feedback.
* **Internal Mechanics**:
  1. Agent maintains Q-table $Q(a)$ and pull count $N(a)$ for 4 routing strategies.
  2. Implements $\epsilon$-Greedy action selection: with probability $\epsilon$, explores random arm; with $1-\epsilon$, exploits $\arg\max Q(a)$.
  3. Decays $\epsilon$ exponentially per step: $\epsilon_{t+1} = \max(\epsilon_{min}, \epsilon_t \cdot 0.995)$.
  4. Updates Q-values incrementally: $Q(a) \leftarrow Q(a) + \frac{1}{N(a)} (R - Q(a))$.
* **User Flow**: Task submitted $\rightarrow$ Bandit selects strategy $\rightarrow$ User approves/rejects $\rightarrow$ Reward $+1$ or $-1$ fed back to update Bandit policy.
* **Dependencies**: `numpy`.
