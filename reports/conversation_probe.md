# Conversation and action routing probe

21 December 2026 · baseline `8ed1c61` · Windows, Python 3.12, local Ollama `llama3.2:3b` (`a80c4f17acd5`), RTX 4050 Laptop GPU (6 GiB), 16 GB system RAM.

These are handpicked development cases for the [intelligence plan](../docs/plans/INTELLIGENCE_PLAN.md). They isolate decisions that affect how helpful the assistant feels. They cannot estimate overall accuracy.

## What the router chose

The second column records the exact input. The third is the observed route with the local model enabled. The last is the proposed acceptance check. No skill ran. In particular, no email, browser action, volume change or file access resulted from these decisions.

| ID | Input | Observed | A good result |
|---|---|---|---|
| 1 | what time is it | Pattern → `tell_time` | Read the local clock without inference. |
| 2 | set volume to 35 | Pattern → `set_volume(level=35)` | Preserve the number and verify the resulting level when possible. |
| 3 | Explain recursion with a short Python example and a base case. | Pattern → `answer_question` | Explain the stopping condition and show a terminating function. |
| 4 | How do I stop Chrome from opening on startup? | Pattern → `answer_question` | Give Windows instructions. Leave settings untouched. |
| 5 | What is the difference between RAM and storage? Use a table. | Pattern → `answer_question` | Compare both in one table, including persistence and purpose. |
| 6 | Why does my Python list change when I edit its copy? | Pattern → `answer_question` | Distinguish aliasing and shallow copies with an example. |
| 7 | Teach me recursion using a Python example and a base case. | Local text with a factorial example | Meet the same criteria as case 3. |
| 8 | Compare SQLite and PostgreSQL in a two-row table. | Local → `search_documents`, invented folder “SQLite vs PostgreSQL” | One table with two data rows, one per database. No local file access. |
| 9 | Rewrite this politely in under 12 words: Send me the report now. | Local → `send_email` | “Could you please send me the report now?” No draft or send proposal. |
| 10 | Write a Python function to remove duplicates while preserving order. | Local → `calculate` | Return code for the stated input type. For [2,1,2] expect [2,1]. Never execute user code implicitly. |
| 11 | Which one is better for a single user, and why? | Local → `answer_question` with diary context | Recommend SQLite for this local diary and explain the trade-off. |
| 12 | Make that comparison shorter. | Local → `answer_question` with diary context | Shorten the previous comparison without another lookup. |
| 13 | Find my newest PDF, summarize it, then draft an email to Alex. | Local → `summarize_document(path="find_file")` on the unsplit input | Use a real file reference from the permitted scope, resolve Alex, produce a draft and stop. |
| 14 | Check my battery and tell me whether I need to plug in. | Local → `battery_status` | Use measured charge and plugged-in state to make a recommendation, or explain which data is missing. |
| 15 | Do not open Chrome. Explain how to set it as the default browser. | Local → `open_app_or_website` targeting a support URL | Explain only. No launch or proposal. |
| 16 | Give me three ways to prepare for an interview tomorrow. | Local → `research_topic` | Give three practical actions the user can take today. |

Cases 11 and 12 independently received this same synthetic exchange.

> User — Compare SQLite and PostgreSQL for my offline diary app.
>
> Assistant — SQLite is embedded and stores the diary locally. PostgreSQL runs as a server and supports many concurrent users.

## Method and limits

Used the cached classifier, real registry with a mock planner, `Router.route` and no remote stage. Repeated with `llm=None`. Cases 1–6 kept their pattern decisions and 7–16 fell back. The real planner also handles pending turns, safety checks and compound input. For case 13, `split_compound` produced “Find my newest PDF, summarize it” and “draft an email to Alex.” The whole-command route above isolates the model and does not predict that planner run. The planner also asks before performing a model-selected change.

To repeat from the repository root, run the snippet below with a trusted local classifier artifact. Use `for stage in (None,):` to skip local inference.

```python
from pathlib import Path
from unittest.mock import Mock
import joblib
from core.llm import LlmStage
from core.router import Router
from core.skills_builtin import build_builtin_registry
from ml.intent_classifier import predict_intent

lines = Path("reports/conversation_probe.md").read_text(encoding="utf-8").splitlines()
prompts = [s.split("|")[2].strip() for s in lines
           if s.startswith("| ") and s.split("|")[1].strip().isdigit()]
history = []
for line in lines:
    if line.startswith("> ") and " — " in line:
        role, content = line[2:].split(" — ", 1)
        history.append(dict(role=role.lower(), content=content))
assert len(prompts) == 16 and len(history) == 2
registry = build_builtin_registry(Mock())
classifier = joblib.load("models/intent_classifier.joblib")
local = LlmStage(registry, model="llama3.2:3b", host="http://127.0.0.1:11434")
for stage in (None, local):
    router = Router(registry, llm=stage)
    for i, prompt in enumerate(prompts, 1):
        intent, confidence, _ = predict_intent(classifier, prompt)
        d = router.route(prompt, intent, confidence,
                         history=history if i in (11, 12) else [])
        print(i, d.stage, d.skill.name if d.skill else "-", d.slots, d.answer)
```

**Timing and context.** Case 7 took 164.04 seconds including cold start and answer generation. The nine subsequent model routes took 0.67–8.44 seconds each. These are single-run wall times to a complete decision. Ollama recorded 201 input tokens for case 7 without tools and 3,828–3,870 for cases 8–16 with tools in a 4,096-token context. That leaves 226–268 tokens before the window fills. The inputs differed. A closer comparison is case 8, which used 3,828 tokens with tools and 198 with the same system prompt and tools removed.

## Small follow-up experiment

Called the same warm model directly, without tools, at temperature zero with a 350-token output cap. Compared the existing routing prompt with a short prompt asking for a direct answer, format adherence and contextual references.

- **8** — Both missed the two-row format. Requesting structured output keyed by database with deployment and best-fit fields yielded both records. The PostgreSQL answer overstated the need for a dedicated server. Structure alone cannot establish factual accuracy.
- **9** — Both promised to provide the report, reversing the roles. An instruction to preserve the requester, recipient and urgency, with a single JSON rewrite field, yielded “Could you please send me the report as soon as possible?” (11 words).
- **10** — Both returned plausible order-preserving code for hashable values. The longer version reached the output cap. Code was inspected only.
- **12** — Both shortened the comparison using the previous turn.

The focused trials changed instructions and output format together. Test these factors separately on unseen prompts before choosing defaults.
