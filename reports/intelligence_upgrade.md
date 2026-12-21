# Conversation and Windows Pilot

Implementation notes for the [intelligence plan](../INTELLIGENCE_PLAN.md) and [OpenUltron integration](../core/pilot/SOURCES.md). The earlier [routing probe](conversation_probe.md) records the baseline.

## Run locally

From the project directory, install dependencies in the Python environment you use for MONDAY, then start the desktop app.

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 app.py
```

Use `/models` to inspect the local model and hosted answer status. With Ollama serving the installed `llama3.2:3b` and `llama3.1:8b` tags, MONDAY prefers the 3B model. You can specify a separate installed answer model with `MONDAY_ANSWER_MODEL`. Switching models can introduce load delays. Pilot's direct controls, Calculator jobs, named reminders and local brief work without a model.

The launcher reserves port 8000 on loopback or chooses another available port when it is busy. The terminal prints the address.

## Pilot

Select **PILOT**, type `/pilot on` or say “Pilot mode”. An amber pointer follows the real mouse. A status bar shows each step while Pilot is working. A Pilot command refreshes the five-minute idle timeout. **Move the mouse yourself or press Escape twice within a second to interrupt a run.** Use `/stop` in the same conversation or say “Pilot off” to exit.

| Example | Result to expect |
|---|---|
| Pilot mode. Add twelve and thirty. | Opens or focuses Windows Calculator. Clicks Clear, 1, 2, +, 3, 0 and =. Reports 42 only after reading it from the display. |
| Now multiply 7 by 8. | Repeats the operation with 7 × 8 and checks for 56. |
| Open Notepad and type "Hello from Monday" | Types into a verified blank editor and checks its contents. Leaves it unsaved. |
| Show controls in Notepad | Reads the visible accessibility tree. Use the actual numbers in the response. |
| Point at #2 · click number two · scroll down | Moves the pointer, clicks an identified control or sends Page Down. These are separate commands. |
| type "an example" into #2 | Enters a single line in a regular edit field. No Enter key is sent. |
| /pilot guide find the search box in Chrome | Uses the local model to suggest a numbered control and point to it. Decide whether to click. |
| Move cursor to 420 300 | Moves to a visible monitor coordinate. Coordinate clicks are unsupported. |

Pilot operates on the interactive Windows desktop. It can start Calculator and Notepad. Open other applications yourself first. Pilot requires stable, visible Windows accessibility information. Unsupported controls, focus changes, ambiguous names, covering windows and changing coordinates can stop a run. Use Calculator's Standard mode. Calculator verification expects English display text and decimal points. The checks for sensitive labels, passwords and system consoles are conservative and incomplete. Monitor the pointer, use non-sensitive windows and handle payments, publishing and destructive operations yourself. A click receipt establishes input only. Calculator and the blank Notepad workflow also check the result.

## Conversations and workflows

- Use `/ask` for a local response. Ask for edits, explanations, comparisons, code and follow-ups. The answer path has no tool schema. Action selection uses up to six relevant eligible skills. Explicit skill patterns retain their own checks. Python syntax checks do not run generated code.
- `/web <topic>` asks for dated public sources. Pages and snippets are identified separately. A missing date is marked unknown. The web reader has size and timeout limits. It does not resolve every source conflict or independently verify the truth of a webpage.
- “Find my newest PDF in Downloads, summarize it and draft an email to Alex.” Resolve any ambiguous contact, review the draft, then ask “send the draft” to see the delivery confirmation. Editing the draft replaces the previous approval. The inbox and SMTP still need independent setup. A comparison of the two most recent reports shows excerpts and shared terms.
- “Check my battery. Will it last my two-hour class?” separates measured values from estimates. “Remind me to call Sam in 20 minutes” and “remind me to read at 7 pm” use the persistent timer service. Use “list reminders” or “cancel reminder read”. Keep the app running for alerts.
- `/brief` lists local calendar entries dated today and pending timers for today. `/brief online in Delhi` additionally requests weather and headlines. “Set brightness to 60 percent” checks Windows WMI for the result. Some external displays cannot be controlled this way.
- `/private on` starts fresh and disables automatic memory and hosted inference. Explicit local writes, screenshots and action audits can still persist. Private mode does not disable networked skills. `/private off` starts a fresh normal session. `/new` clears session context. `/memories` lists up to 50 saved facts. `/forget <exact key>` removes a saved fact and leaves historical logs intact.

The HTTP command endpoints require loopback access. Cookies and tab IDs isolate conversations, recent turns, drafts, request deduplication and approvals. They are a convenience for one desktop owner. Contacts, explicitly saved facts, files and timers are shared. Session state and duplicate protection are in memory and expire. Use the same `request_id` for a retry and send the returned `approval_id` for the pending decision. Cancellation is cooperative. Already completed actions remain in effect.

## Settings

Use [the example configuration](../.env.example) for switches. Process variables take priority. Restart after changes.

| Setting | Purpose |
|---|---|
| `MONDAY_INTELLIGENCE=off` | Disables the added conversation heuristics and workflow dispatch. |
| `MONDAY_PILOT=off` | Disables Pilot separately. It requires explicit activation when enabled. |
| `MONDAY_LLM=off` | Disables local model calls. The configured Ollama host must be loopback. |
| `MONDAY_LLM_MODEL`, `MONDAY_ANSWER_MODEL`, `MONDAY_PREWARM=on` | Set installed selection and answer models or warm the default model at startup. |
| `MONDAY_VISION_MODEL`, `MONDAY_EMBED_MODEL` | Optional exact local tags for screenshot analysis or hybrid document retrieval. Neither is downloaded automatically. |
| `MONDAY_WEB=off` | Disables the added web research path and online skills marked as such. This is not a firewall for browser voice recognition or third-party apps. |
| `MONDAY_GMAIL_DRAFTS=on` | Allows the ordinary email composer to create a remote Gmail draft when credentials are configured. Document workflows use local drafts. |
| `MONDAY_REMOTE_LLM=on` | Enables explicit hosted requests using `/cloud <question>`. Only the prompt and system instructions are sent. Avoid including sensitive material in the prompt. |
| `MONDAY_REMOTE_PROVIDER`, `MONDAY_REMOTE_MODEL` | Use `gemini` (default), `openai` or `openrouter`. Select a supported model ID for OpenAI or OpenRouter. Set `GEMINI_API_KEY`, `OPENAI_API_KEY` or `OPENROUTER_API_KEY` in the process environment. Gemini also supports the existing local credential loader. |
| `MONDAY_SHARE_SCREEN=on` | Separately permits Gemini screenshot analysis on explicit screen requests when remote inference is enabled and Gemini is selected. Local vision is tried first. |

Hosted services may charge for usage. The OpenAI adapter uses [streamed Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) with storage disabled and no tools. No provider key is needed for the local experience.

## Verification on Windows

```powershell
py -3.12 -m pytest -q -m "not network"
py -3.12 -m reports.pilot_smoke
py -3.12 -m reports.intelligence_eval --model llama3.2:3b --model llama3.1:8b
```

- **1,401 tests passed, 2 skipped and 4 network tests deselected after integration with main.** This includes local Ollama integration tests, 200 offline contract cases and simulated Pilot actions. The contract cases check decisions and supported effects. They cannot establish human-rated answer quality.
- **Windows smoke test passed.** The separate desktop read a real Win32 button through UI Automation, displayed both click-through overlays and hid them. It uses pywin32. No real pointer movement, typing, external messaging, hosted generation, brightness changes or screen uploads were used for these checks.
- **Browser checks passed.** Headless Chrome replayed streaming responses for both Pilot toggles and a formatted answer, retained a draft, rendered code and a table, and treated supplied HTML as text. A second run used the actual Uvicorn server, session cookie and local Ollama model. It toggled Pilot with the OS overlay mocked, rendered a stack and queue comparison, then resolved “Which one comes first?” to the stack.
- **Launcher check passed.** The desktop application started in test mode while another listener occupied the requested port. The listener was still reachable afterwards.
- **Development measurements.** On the SQLite comparison, the 3B prompt fell from 3,828 tokens to 173 with the first tool-free prompt and 81 with the final comparison prompt. Both installed models selected the text path on seven writing cases. On the eighth case, the raw 3B router chose the date for a battery question. The full planner handles this request with a measured battery workflow before model selection. Fifty warm repeats per path gave p95 of 16 ms for the clock routing decision and 828 ms for a complete short structured rewrite. These timings exclude UI, speech and handler execution.
- **Remaining evaluation.** The 80 local answer samples showed occasional factual and wording errors. The final comparison check produced distinct mechanisms and examples for four pairs, but the 3B model still mischaracterized the default PostgreSQL architecture. Table checks enforce structure and reject repeated mechanisms. They do not verify facts. The plan's human-rated quality thresholds, broad web-source accuracy, real app input across different Windows configurations, hosted quality and costs remain unverified. No general capability to automate arbitrary applications is claimed.
