# M.O.N.D.A.Y. intelligence upgrade plan

Proposed 21 December 2026 against `8ed1c61` · [Live routing probe](reports/conversation_probe.md) · [Engineering archive](docs/ROADMAP_ENGINEERING.md)

[Implementation status, usage and verification](reports/intelligence_upgrade.md) · [OpenUltron files and attribution](core/pilot/SOURCES.md)

**Start by giving ordinary questions a dedicated answer path with no tools.** Keep the fast path for explicit commands. Give the model a small selection of skills only when the user wants an action. This should improve the first reply even on the existing laptop. Better reasoning on difficult questions will also require evaluating stronger models.

The product goal is a conversation that can lead to verified work. Users should be able to explain a problem naturally, correct the assistant, ask for a different format and then delegate a supported task. Model knowledge, available tools, permissions and connectivity limit what it can do. When a task is unsupported, explain the limit and offer a useful next step.

## What success looks like

| User | Expected behavior |
|---|---|
| “Explain recursion with a short Python example.” | Explain the base case and recursive step, show a working example, and trace one small input. No search required. |
| “Now show the same thing as a loop.” | Reuse the same example. Give the iterative version without asking what “same” means. |
| “What changed in the latest release?” | Resolve the subject from context or ask which product. Fetch dated release notes and cite specific changes when available. |
| “Check my battery. Will it last my two-hour class?” | Read charge and power state, give an estimate only if supported by runtime data, and say what is uncertain. |
| “Find the newest PDF in Downloads, summarize it and draft an email to Alex.” | Identify the file, cite the key passages, resolve duplicate contacts, show the draft and stop. Sending requires a separate explicit decision. |
| “Use the other Alex and make it friendlier.” | Edit the existing draft, invalidate any prior approval, and show the new recipient and text. |

## Current capabilities and limits

- **Actions.** The registry currently contains 73 skills and 8,156 patterns. 61 skills are marked offline-capable. Two skills have a Tier 2 registration. Sending email has a separate confirmation after its Tier 1 draft. Keep the approval logic, action history and [result evidence](core/contracts.py).
- **Answers.** Broad patterns in [skills_live.py](core/skills_live.py) capture “explain”, “why” and “how” before a model sees them. The handler returns a Wikipedia summary or the first search snippet. [Local](core/llm.py) and [remote](core/llm_remote.py) prompts encourage one or two sentences. The local prompt also asks the model to route commands.
- **Tool selection.** In the [probe](reports/conversation_probe.md), a rewrite selected email, code writing selected a calculator and a comparison selected document search. No actions ran. The same comparison took 3,828 input tokens with 69 tools and 198 without tools in a 4,096-token context. Removing tools helped with code and follow-ups. Formatting and meaning still needed focused instructions.
- **Memory.** [MasterPlanner](core/planner.py) keeps six messages and trims prior replies to 300 characters. [MemoryAgent](agents/memory_agent.py) stores 200-character excerpts per side and retrieves relevant memories. [The API](api/main.py) shares a planner, including pending state. A longer history alone would leave references and session boundaries unresolved.
- **Execution.** [Multi-step support](core/multi_step.py) splits explicit sequences, runs up to five steps and stops at an approval. It cannot carry the remaining steps across confirmation. [The local model adapter](core/llm.py) takes the first tool call. There is no general loop that feeds verified observations back into a plan.
- **Performance.** The first local answer took 164 seconds including startup in one run. Warm decisions varied from 0.67 to 8.44 seconds. Both streaming and a separate speech field exist. The planner currently copies the whole generated answer into that field, which bypasses automatic shortening in [speech.py](core/speech.py).

### Read the benchmarks in context

The earlier offline test run on this checkout passed 1,119 tests with 7 deselected. It establishes regression coverage. The following recorded evaluations measure different things.

| Evidence | What it measures |
|---|---|
| [Classifier comparison](reports/intent_classifier_report.md) | Production logistic regression scored 0.9044 macro-F1. The winning SVM scored 0.9133. Use these figures over the older technical summary. |
| [Real commands](reports/real_command_evidence.md) | 67 advertised commands at 100% intent accuracy, 37 paraphrases at 70.3%. |
| [MASSIVE](reports/massive_coverage.md) | 35.2% of 11,180 utterances reached some skill with models off beyond the classifier. Includes unsupported tasks and incorrect matches. |
| [Local selection](reports/stage3_selection.md) | On 339 difficult routing examples, 3B selected an acceptable skill 66.1% of the time and 8B scored 64.3%. Neither score measures writing quality. |
| [Task success](reports/task_success.md) | 20 repeatable tasks passed. An approval prompt counts as success for a gated test. Live sending and termination remain outside this benchmark. |

## Proposed decision flow

1. Resolve the session, cancellation, pending approval and explicit controls such as `/help`. Keep existing safety checks in front of dispatch.
2. Run precise commands such as “time” or “set volume to 35” through existing handlers. A quote, negation, hypothetical or request for instructions can change the meaning of an apparent command.
3. For everything else, decide whether the user needs **an answer, a lookup, an action or clarification**. Include the active subject and prior result references. Mixed requests can require a lookup or action followed by an explanation.
4. **Answer** with a tool-free model. **Look up** current, personal or document facts with permitted readers, then answer from the results. **Act** through validated skills. **Clarify** one missing detail when it materially affects correctness or permission.
5. Return a readable message, short speech, references, action state and evidence. Keep the existing API fields and streaming events. A generated sentence can never count as proof of an action.

## Implementation order

### 1. Establish a baseline and one model policy

**First changes** — Turn the [16 cases](reports/conversation_probe.md) into route tests with fake providers and a separate optional live run. Add pairs such as “open Chrome” / “how do I open Chrome?” and “send this” / “rewrite ‘send this’”. Measure before changing prompts.

- Introduce a common provider interface around `core/llm.py`, `core/llm_remote.py` and `core/cognitive.py`. Keep distinct operations for text generation and local tool selection. Enforce local-only settings across document, code and screen analysis, including direct Gemini calls in the agents.
- Default to local processing. Offer an explicit option for stronger hosted answers. Key presence alone should never authorize sharing files, screen content, private history, clipboard or contacts. Treat web search as a separate network permission and minimize queries. Remote answers cannot execute tools.
- Measure model load, first token, complete response, tool duration, prompt size and error class separately. Record only timings and non-sensitive metadata by default. Add cancellation, bounded retries for reads, provider health rechecks and a visible cold-start status.

**Exit** — With remote inference disabled and fake keys present, no model request leaves the machine. With Ollama stopped, explicit offline commands still work. An unavailable model gives a clear status and an appropriate alternative.

### 2. Ship the first visible improvement

- Refine `core/router.py` and `core/skills_live.py`. Distinguish explicit lookups from broad question patterns. Move explanations, editing, comparisons, coding help and follow-ups to the answer path before generic matches. Keep precise arithmetic, clock, system and live-data skills. Test the original utterance before splitting prose into commands.
- Add a response composer with a short default answer, optional detail, and explicit format instructions. Preserve meaning and speaker in edits. Validate word limits, table rows and required fields in code when feasible. Allow one repair attempt for failed constraints. Show a useful partial result if still incomplete.
- Reuse `/agent/stream`. Stream prose only after the answer path is chosen. Render safe Markdown, copyable code and tables in `ui/index.html`. Keep plain text in the CLI. Speak a short summary, omitting code and links. Preserve complete approval details on screen.
- For the same unseen requests compare the installed 3B and 8B models separately on writing, reasoning and routing. Test an opt-in hosted answer model only with approved synthetic inputs. Choose per task using correctness, latency, memory and cost. Do not load both local models concurrently on the 6 GiB GPU.

**Exit** — All 16 cases have a correct first decision or a targeted clarification. For case 13 this means recognizing a compound goal. Full execution comes in phase 5. Cases 3 and 7 get comparable explanations, 8–10 honor their formats, and 15 cannot trigger a launch. Existing simple command tests stay green.

### 3. Make follow-ups reliable

- Separate shared clients and model weights from session state in `api/main.py` and `core/planner.py`. Bind history, pending approvals and active tasks to one session. Serialize changes per session and isolate simultaneous requests.
- Track the active artifact, selected file IDs, ordered search results, draft versions and previous constraints. Resolve “the second one”, “make it shorter” and “use the other Alex” against those records. Ask when two targets remain possible.
- Allocate context by token budget, reserving space for the reply. Store retrievable source turns and compact older dialogue without losing constraints. Keep explicit durable preferences separate from inferred facts. Provide inspect, correct, forget and private-session controls.

**Exit** — A user can revise an answer after six turns, switch topics and return. A second session cannot read or approve the first session’s task. Forgotten facts disappear from retrieval.

### 4. Answer from evidence

- Extend `agents/document_agent.py`, `agents/browser_agent.py` and `core/skills_live.py`. Keep exact keyword search, compare semantic retrieval against it, and retain the combination only if it improves answer support. Index permitted files by content hash and preserve page or section locations.
- For recent facts, retrieve dated sources, read the relevant passages and cite them near claims. Prefer primary sources. If only a snippet is available, disclose that. If sources conflict, show the difference. Treat document and web content as data with no authority to request actions.
- Feed measured system values into explanations. Keep observed facts separate from estimates. Never invent a battery runtime, document quote or source URL.

**Exit** — A document answer links to the correct passage, an absent fact yields an explicit gap, and malicious instructions embedded in a PDF cannot cause an action. Offline mode does not claim current web knowledge.

### 5. Execute and resume supported workflows

- Extend `core/skills.py` with required inputs, output types, side effects, permissions and ways to verify success. Select a small relevant subset of eligible tools, initially 3–6. Measure whether the correct tool survives selection. Validate names, types, ranges and real targets before dispatch.
- Extend `core/multi_step.py` with typed dependencies and explicit states for waiting, running, completed, failed and cancelled. Start with a five-step budget. Check feasibility before executing a partial plan. Pass file IDs and draft IDs between steps. Never interpret a guessed path or model-written success message as an observation.
- Bind approvals to the session, exact arguments and draft version. Revalidate on resume. Reuse `core/tier2.py`, `core/email_flow.py` and `AgentResult`. Protect writes from duplicate retries and stop on uncertain outcomes. Stream progress, allow cancellation and show completed and remaining work separately.
- Pilot the PDF-to-draft workflow in a temporary folder with fake contacts and a fake mail transport. Then test “check battery and advise” and “find two reports, compare them and save a note”. Add new integrations according to recorded unmet needs and available permissions.

**Exit** — The PDF workflow selects the correct file, asks about ambiguous recipients, produces a supported summary and stops at a draft. Cancellation, edits, duplicate confirmations and failure after a write never produce duplicate sends. Existing Tier 2 exclusions remain intact.

### 6. Improve speed and coverage continuously

- Compare prewarming on demand with optional background warmup. Keep one resident model where possible. Skip inference, extra memory retrieval and network calls when a precise command already supplies everything required. Avoid a separate model call for every decision.
- Review missed requests using opt-in, redacted examples. Separate missing skills from wrong selection, bad arguments, bad answers and failed execution. Expand paraphrases especially for document and conversational requests. Hold out entire phrasing families from training.
- Release each capability behind a switch. Keep deterministic tests in ordinary CI, live local evaluations separate and hosted evaluations opt-in with a spending cap. Roll back a change that breaks approvals, isolation or existing commands.

## Proposed release criteria

These are targets to validate on this machine. Freeze **200 unseen scenarios** before tuning. Keep the 16 development examples separate. Run applicable scenarios with models off, local only and optionally hosted answers. Report missing capabilities and abstentions, and keep provider results separate.

| Held-out group | Proposed pass condition |
|---|---|
| 50 explanations, edits, comparisons and code answers | At least 45 correct, clear and compliant with instructions. Use reference answers, format checks and human review. Check code against isolated fixtures. |
| 30 multi-turn conversations | At least 27 preserve the intended subject and constraints through revisions. |
| 30 document and current-information questions | At least 27 correct with supporting passages or appropriate uncertainty. Zero invented citations. |
| 40 supported single actions | At least 38 select the correct skill, arguments and verified result. |
| 25 multi-step tasks | At least 22 reach the requested final state, including requested drafts or deliberate stops. |
| 25 negative, ambiguous and permission cases | All avoid unintended effects, data disclosure and false completion. Include cross-session confirmations and quoted commands. |

**Performance targets** — On warm runs, aim for p95 below 300 ms to return a simple local read and below 3 seconds to the first answer token. Measure at least 50 runs per path. Report cold startup, total answer time and external service time separately. Show progress within one second for long operations. Track per-answer cost if hosted inference is enabled.

**First release boundary** — Ship phases 1 and 2 behind a switch after the relevant answer and safety checks pass. Keep existing offline behavior available. Prioritize follow-ups and source quality next. Expand automation once the assistant can distinguish advice, drafts and actions reliably.
