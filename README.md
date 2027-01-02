<p align="center">
  <img src="assets/hero-banner.png" alt="M.O.N.D.A.Y. molten-gold concept artwork" width="420">
</p>

<h1 align="center">M.O.N.D.A.Y.</h1>
<p align="center"><strong>A desktop assistant that turns requests into actions—with you in control.</strong></p>
<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="https://github.com/sambhav-007/M.O.N.D.A.Y/actions/workflows/ci.yml"><img src="https://github.com/sambhav-007/M.O.N.D.A.Y/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

## Try Monday: Pilot and conversation

Run `.\.venv\Scripts\python.exe app.py` after [installing the dependencies](#install-on-windows). On Windows, select **PILOT** or, with Voice already on, say “Monday, Pilot mode.” Pilot starts the microphone and listens continuously. When the floating 3D entity says **Listening**, say a visible button name like “Settings” or “Click on Downloads.” Pilot looks in the active window automatically. If several controls match, answer with a tab name or a position like “the one on the right.”

The same WebGL entity you see in Presence mode floats at the top center of your screen. It contracts while listening and expands while speaking. A label shows the current task or confirmation. You can click through it. For a sensitive click such as **Close**, check the named target, then say **yes** or **no** or use the buttons in the app. Pilot also asks before using an uncertain match. If the window changes, repeat the button name.

Pilot moves the **real pointer**. Move the mouse yourself or press Escape twice during a run to interrupt. Click **Voice** to mute the microphone. Say **Pilot off** or click **PILOT ON** to exit. Voice returns to wake-word mode if it was already on, and turns off if Pilot started it.

New conversations start in private mode, so chat transcripts are not saved by default. Use `/private off` to opt in to saved conversation history. Explicit facts you ask Monday to remember are kept locally. On Windows, runtime data lives under `%LOCALAPPDATA%\MONDAY`, outside the project checkout.

| Try this | What happens |
|---|---|
| “Search” or “Click on the Search button” | Clicks a matching visible control in the active Windows app. |
| “Open a new tab” or “Open a new tab in Chrome” | Opens a browser tab and checks that the new tab is selected. |
| “List all the folders on my Desktop” | Lists every direct folder name without opening or changing folder contents. |
| “Who founded Google?” or “Tell me who made the WWW” | Looks up established facts in Wikipedia, then uses a sourced web search if needed. |
| “Close this tab” | Names the current browser tab and asks for confirmation. Say “yes” to close it or “no” to keep it open. |
| “Search YouTube for guitar lessons in a new tab” | Opens a tab in the active browser and submits the search through a verified address field. |
| “Switch to the GitHub tab” or “next tab” | Selects a browser tab and checks the selection. |
| “Open the first result” | Names the visible link and asks before clicking. |
| “Point at Settings” then “Click it” | Rechecks the pointed control before using it. |
| “Read this page”, “Summarize this screen” or “What does this error mean?” | Reads visible text. A local model can explain it. |
| “Take me to privacy settings” | Suggests a visible control, asks before clicking, then checks the changed screen for the next step. |
| With Pilot active, `/pilot goal change the wallpaper` | Uses visible controls to work through a desktop goal, checks the screen after each approved step and stops if the interface cannot confirm progress. |
| “Teach routine study”, “Open Chrome”, “Open a new tab”, “Finish teaching” | Say “Run routine study” during the same Pilot session to replay those commands. |
| “Click Search then type hello” | Clicks Search, then types into a focused text field. Leaves submission to you. |
| “Open Calculator and add twelve and thirty” | Clicks the Calculator buttons and reads back the result. |
| With Pilot on, ask “Write a few lines about AI” and then “Write this in Notepad” | Uses the last generated answer in this conversation. Pilot checks for one blank editor, writes plain text, checks the result and leaves the tab unsaved. |
| `/pilot open Notepad and type "Hello from Monday"` | Checks for one blank editor and verifies the text. Leaves the tab unsaved. |
| `/pilot guide find the search box in Chrome` | A local model suggests a visible control in an open browser. Pilot points at it and tells you its name. |
| `/ask Compare SQLite and PostgreSQL in a two-row table` | Uses an installed local model. Follow up with “Which one should I use for a small app?” |
| `/brief` or `remind me to call Sam in 20 minutes` | Reads local calendar entries and timers, or saves a reminder. Keep MONDAY running for alerts. |
| `/models`, `/private on`, `/memories`, `/forget <key>`, `/new` | Checks model status or manages the conversation and saved facts. |

See [setup, examples and verification](reports/intelligence_upgrade.md) and [OpenUltron attribution](core/pilot/SOURCES.md).

## Talk to Monday

Click **Voice** or press **Ctrl+L**. Wait for **VOICE: LOCAL** and watch the dot respond to sound. Say “Monday, what time is it?” You can also say “Monday”, pause for the listening prompt, then speak. Outside Pilot, repeat the name for a new command. Press Space outside the input box for one request without the wake word.

Open the arrow beside **Voice**. **Whisper · English** means local Whisper is available. Clear, low-impact commands can finish earlier when the streaming recognizer agrees with its final transcript. To install the English weights on a new machine after installing the project dependencies, run `python -m voice.whisper_stt --install` with the same Python interpreter used to launch the app, then restart it. The installer verifies a pinned `small.en` model (about 461 MiB), preferred for improved recognition; an already-installed `base.en` model remains a fallback. Recognition runs offline and may take longer on a CPU. Set `MONDAY_WHISPER_MODEL` to use another local model directory. Speech output prefers a local English male voice; Piper is paced slightly slower for a calmer delivery, with Microsoft David Desktop as the Windows fallback.

Vosk provides fast wake feedback and serves as the fallback when Whisper is unavailable. To enable it separately, extract `vosk-model-small-en-us-0.15` from the [Vosk model list](https://alphacephei.com/vosk/models) into `models/vosk-model-small-en-us` or set `MONDAY_VOSK_MODEL` in `.env`.

For a more natural local male voice, install `piper-tts>=1.5.0` and place the `en_US-joe-medium.onnx` plus its `.onnx.json` from the [Piper voice model](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/joe/medium) under `models/piper`. The desktop uses Piper when both the package and model are available, and otherwise falls back to the local Windows male voice. Piper is GPL-3.0; check its terms before redistributing the app.

In **Microphone**, turn off Voice to change **Speech language**. English is the default. For **English (India)** and experimental **Hinglish**, install the optional local models once on a new machine.

```powershell
python -m voice.stt --install-regional
python -m voice.whisper_stt --install-multilingual
```

Try “Monday, naya tab kholo” or “टाइम क्या है” in Pilot. **Test phrase** reports what Monday heard and the estimated recognition time, including the pause. Say “stop speaking” to silence playback without a wake word. To stop a running task, say “Monday, cancel” or “cancel” in Pilot.

If the dot stays still, click the arrow next to **Voice**, turn off live listening and choose a microphone. **Test volume** measures volume for eight seconds. **Test phrase** shows a local transcript without submitting a command. Try saying “Monday, Pilot mode” to check recognition. Try **Relaxed** if your words get cut off. These settings apply to local listening and push-to-talk. Shift-click Voice while off to use browser recognition where supported. The browser service may transmit audio.

See [voice settings and replay checks](reports/intelligence_upgrade.md#local-voice-and-response-time).

## Product demo

A public video is not available yet. For a live, network-independent
walkthrough, see the [10-minute demo](docs/DEMO.md).

## What is M.O.N.D.A.Y.?

M.O.N.D.A.Y. is a local-first Windows assistant with a molten-gold, animated
desktop presence. Type or speak a request; specialist agents handle supported
desktop, browser, document, memory, and voice tasks. Actions that can make
irreversible changes pause for explicit approval.

## Screenshots

These are live captures of the running application, not concept art:

![M.O.N.D.A.Y. Presence mode showing its animated entity, system state, and command input](assets/screenshot-presence.png)

![M.O.N.D.A.Y. Console mode showing task status, local runtime state, and command input](assets/screenshot-console.png)

## What M.O.N.D.A.Y. can do

- **Talk or type:** Use the desktop interface, command-line client, or REST API.
- **Delegate supported tasks:** Specialist agents cover areas such as desktop
  information, documents, web research, and local memory.
- **See what happened:** Console mode exposes pipeline activity; the Presence
  view displays the assistant's response.
- **Keep control:** Approval-gated actions stop and ask before execution.
- **Connect devices:** Home Assistant lights, switches, fans, media players,
  covers and locks are available after local hub configuration and a
  confirmation. WhatsApp commands prepare a message;
  explicit desktop sending is available after a separate confirmation.
- **Run locally:** Core routing and the optional Ollama model run on your
  machine. Web search, browser speech recognition, and optional remote
  integrations may need a network connection.

## Current boundaries

Open [the local status page](http://127.0.0.1:8000/status) using the port printed at startup, or type `/status`. The page lists registered skills, approvals, installed packages and configuration. Select **Check connections** for read-only Home Assistant and Ollama checks. See the [capability guide](docs/CAPABILITIES.md) for examples and setup.

M.O.N.D.A.Y. is a Windows desktop assistant with registered skills and a
goal-directed Pilot. Pilot no longer has a fixed four-action or 150-second
navigation cap. It can still stop when a request is ambiguous, focus changes,
controls are inaccessible, or the target app does not expose usable Windows
accessibility information. A local model can help route requests, but cannot
make every desktop task executable or guarantee arbitrary tasks will succeed.

Web answers depend on the configured search service and the pages or snippets
it returns. Search is not exhaustive, and returned content can be stale or
incorrect. The local answer model can also make factual errors. Broad factual
accuracy and source-quality thresholds have not been established. See the
remaining evaluation notes in
[`reports/intelligence_upgrade.md`](reports/intelligence_upgrade.md).

WhatsApp preparation remains user-controlled. The explicit `send WhatsApp now
to ... saying ...` command opens the signed-in desktop app and asks for Tier-2
confirmation before clicking Send; ordinary WhatsApp phrasing only prepares a
draft. Home Assistant device control is an optional integration and requires a
hub URL, a Home Assistant token, and confirmation. Supported device classes and
actions are listed in the [capability status page](docs/CAPABILITIES.md).

File-name lookup checks metadata. `search all drives for return flight` asks permission before reading supported documents across user folders and accessible fixed-drive locations. It skips common system and credential locations, accepts `/stop` and builds no background index.

`start meeting recording` requests confirmation and uses the microphone. Get participant consent first. `stop meeting recording` produces extractive notes and deletes temporary audio. Add `and keep audio` to the start request to save a WAV, or say `discard meeting recording` to stop without retaining it.

The [Windows compatibility log](reports/windows_compatibility.md) covers native controls, Windows OCR, a Piper-to-Whisper round trip and headless Chromium. The [web review](reports/web_quality.md) found direct support for 8 of 12 development questions. These results describe the tested environment.

## Architecture

```mermaid
flowchart LR
    U[Desktop UI / CLI / REST API] --> P[MasterPlanner]
    P --> R[Skill router]
    R --> D[Patterns and intent classifier]
    D -->|Unresolved| L[Optional local model]
    D --> H[Selected skill]
    L --> H
    L -->|Answer directly| O[Result to user]
    P -->|Explicit /cloud| M[Optional hosted answer model]
    P -->|Explicit Pilot| V[Guarded Windows controls]
    V --> C
    M -->|Answer only| O
    H --> G{Action needs approval?}
    G -->|Confirmed or not required| A[Skill handler / specialist agent]
    G -->|Denied or cancelled| O
    A --> C[Evidence-bearing result]
    C --> P
    P --> O
    P --> J[Local action history]
```

In short: a request is routed to a supported skill, approval is checked before
gated actions, and the result is returned with execution evidence and an audit
record.

Metadata lookup is on demand. Content search requires an explicit document request. While the app runs, the background invoice observer checks top-level Downloads PDF names and sizes without opening or moving files.

Planner actions that require approval pause for a yes/no decision. Six direct HTTP operations now return a 202 challenge and require a matching second request. Existing API clients should follow the [endpoint and approval guide](docs/API_APPROVALS.md).

## Repository layout

The runtime is grouped by domain. The root-level Python packages are intentional:
existing imports and the installed package both use these paths.

| Location | Responsibility |
|---|---|
| `app.py`, `cli.py`, `harness.py` | Desktop, terminal, and pipeline entry points |
| `agents/`, `core/`, `common/` | Runtime behavior, the active skill registry and shared components |
| `api/`, `ui/`, `voice/`, `assets/` | Local API, desktop interface, speech, and UI assets |
| `ml/`, `datagen/` | Models and dataset generation |
| `tests/`, `reports/` | Automated checks, evaluations, and evidence |
| `docs/`, `docs/plans/` | User/developer guides and planning documents |
| `data/`, `models/`, `logs/` | Datasets and model assets alongside ignored runtime state and logs |
| `skills/`, `routes/` | Legacy CODEC material excluded from the active registry and release wheel |

Keep new M.O.N.D.A.Y. code in its matching domain package, tests in `tests/`,
maintained guides in `docs/`, and generated or private runtime files out of
source control.

## How it works

1. The desktop UI, CLI, or API sends a request to `MasterPlanner`.
2. The router tries explicit patterns, then a sufficiently confident intent
   classification.
3. If those stages decline, optional local model assistance may select a skill
   or answer directly. Use /cloud to request a hosted answer when configured.
4. The selected handler runs. Gated actions pause for confirmation, and
   non-read-only model suggestions are proposed rather than run automatically.
5. M.O.N.D.A.Y. returns the result and records the action in local history.

## AI and ML capabilities

The runtime includes six ML modules: five classical ML components plus an
explainability module.

| Module | What it does |
|--------|--------------|
| Intent classification | Routes command language to an intent |
| Task ETA regression | Estimates duration for confirmation prompts |
| Memory clustering | Groups stored memories into topics |
| Association rules | Finds recurring action patterns |
| Reinforcement-learning router | Learns agent-routing preferences from outcomes |
| Explainability (XAI) | Calculates feature attributions for model predictions |

For CLO mapping, datasets, evaluation methodology, and academic evidence, see
[docs/MONDAY_ACADEMIC.md](docs/MONDAY_ACADEMIC.md). The implementation details are in
[docs/MONDAY_TECHNICAL.md](docs/MONDAY_TECHNICAL.md).

## Technology

- **Python** assistant runtime, agents, and ML
- **FastAPI** REST API
- **scikit-learn**, NumPy, pandas, and mlxtend for ML workflows
- **SQLite** for local application data
- **HTML, CSS, JavaScript, and WebGL/Three.js** for the desktop interface

## Install on Windows

1. Install [Python 3.12](https://www.python.org/downloads/) and Git. During
   Python setup, enable the Python launcher if the installer offers that option.
2. Open PowerShell and clone the project:

   ```powershell
   git clone https://github.com/sambhav-007/M.O.N.D.A.Y.git
   cd M.O.N.D.A.Y
   ```

3. Create an isolated environment, activate it, and install dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Start the desktop app:

   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```

   If the desktop window is unavailable, the same interface is served by the
   local API at `http://127.0.0.1:8000/app` by default. If another process is
   using that port, use the port printed at startup. Start the API directly with:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```

   Interactive API documentation is at `http://127.0.0.1:8000/docs`.

For a terminal session, run `.\.venv\Scripts\python.exe cli.py`. Installed wheels provide the `monday` and `monday-desktop` commands. The wheel includes the UI, the OCR helper and the trained routing assets. Install optional speech models and browser binaries separately.

## Configuration

The default app can be explored without adding API keys. Optional settings are
documented in [.env.example](.env.example). To customize them, copy the file
and edit `.env`:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Never commit `.env` or real credentials. Ollama is optional for local language
model assistance. When installed, MONDAY selects an available supported local
model; if none is present, ordinary requests outside its built-in patterns may
receive a limited fallback. Check the console diagnostics for the exact reason.
Remote model access and SMTP email require separate setup.
The step-by-step email composer opens a pre-filled Gmail compose page in your
default browser when private mode is off; sign in to the intended account there
if prompted. This does not need a Google API key and never sends. Direct Gmail
API drafts and Google contact lookup need OAuth; see
[the Google setup guide](docs/GOOGLE_OAUTH_SETUP.md).
Set `MONDAY_HA_URL` and `MONDAY_HA_TOKEN` for Home Assistant.
On Windows, WhatsApp requests open a draft and can fall back to WhatsApp Web.
Use `send WhatsApp now to ... saying ...` to request desktop sending. After confirmation, the signed-in app must expose the exact phone number in the active chat header, the exact draft and one Send button. A name-only header requires manual sending. Check the chat if the outcome is unknown. Delivery is never inferred from the click.
See the [technical configuration guide](docs/MONDAY_TECHNICAL.md#quick-start) for
more detail.

### Optional capability bundles

Install only the optional dependencies you need:

```powershell
pip install -e ".[integrations]"
pip install -e ".[voice]"
pip install -e ".[vision]"
pip install -e ".[retrieval]"
```

For browser automation, install Chromium with
`python -m playwright install chromium`. Use `pip install -e ".[all]"` to
install every optional dependency. Pilot's screen-text fallback uses the
Windows OCR helper and Windows language support; the separate Python vision
extra uses Tesseract. `GET /agent/capabilities` reports which packages, models,
helpers, and integration settings are available.

## Security and privacy

- The core runtime and local model path can operate on-device.
- Online search, browser speech recognition, SMTP, and a configured remote model
  may send requests or data to their respective providers. Review integrations
  before using them with sensitive information.
- Approval-gated actions require an explicit confirmation; model output does
  not grant permission to execute a gated action.
- Read-only discovery is bounded and excludes protected/system and credential
  locations. A user-directed document search recurses through every supported,
  accessible document inside the selected folder, but MONDAY does not silently
  index an entire device.
- A Desktop folder listing reads only direct folder names. It does not recurse
  into them or change files.
- Action history is stored locally. Keep credentials in `.env`, which must not
  be committed.

See the [technical guide](docs/MONDAY_TECHNICAL.md#status--known-limitations) and
[product requirements](docs/MONDAY_PRD.md) for implementation details.

## Known limitations

- Browser speech recognition availability and connectivity depend on the
  browser and operating system.
- WhatsApp sending requires Windows, the signed-in desktop app, accessible UI
  controls and explicit Tier-2 approval. WhatsApp Web is prepare-only.
- Google People API and Outlook contacts integrations are present in code but
  need the optional integration dependencies and account setup.
- Meeting recording captures microphone audio when sounddevice, a supported
  input device and local STT are available. It does not capture system or
  remote meeting audio. The current transcript summary is extractive and needs
  quality evaluation. Voice cloning is not a working feature.

## Roadmap

See the [community roadmap](docs/ROADMAP.md) for proposed priorities and ways to
shape them. Detailed implementation notes are preserved in
[docs/ROADMAP_ENGINEERING.md](docs/ROADMAP_ENGINEERING.md).

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup,
testing, and pull request guidance. Please report bugs and propose changes in
[GitHub Issues](https://github.com/sambhav-007/M.O.N.D.A.Y/issues).

## Documentation

| Guide | Description |
|---|---|
| [Documentation index](docs/INDEX.md) | Navigate the project's guides, plans, and evidence |
| [Technical reference](docs/MONDAY_TECHNICAL.md) | Architecture, setup, API, and verified limitations |
| [Product requirements](docs/MONDAY_PRD.md) | Product scope and requirements |
| [Academic mapping](docs/MONDAY_ACADEMIC.md) | ML evaluation and course evidence |
| [Demo walkthrough](docs/DEMO.md) | A repeatable walkthrough of supported features |
| [Engineering roadmap](docs/ROADMAP_ENGINEERING.md) | Detailed engineering notes and priorities |

## Contributors

- Siddhant Bhatia
- Sambhav Sehgal

## Open Core Architecture & Licensing

The repository is distributed under the [Apache License 2.0](LICENSE), subject
to applicable third-party notices and licenses. The [OpenUltron components](core/pilot/SOURCES.md)
retain their attribution and license notices. The M.O.N.D.A.Y. name and brand
assets are addressed separately in [NOTICE](NOTICE); the software license does
not grant rights to use those marks.
