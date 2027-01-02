<p align="center">
  <img src="assets/hero-banner.png" alt="M.O.N.D.A.Y. molten-gold concept artwork" width="420">
</p>

<h1 align="center">M.O.N.D.A.Y.</h1>
<p align="center"><strong>A desktop assistant that turns requests into actions—with you in control.</strong></p>
<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="https://github.com/sambhav-007/M.O.N.D.A.Y/actions/workflows/ci.yml"><img src="https://github.com/sambhav-007/M.O.N.D.A.Y/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

## Try Pilot and conversation

Run `py -3.12 app.py` after [installing the dependencies](#install-on-windows). On Windows, select **PILOT** or, with Voice already on, say “Monday, Pilot mode.” Pilot starts the microphone and listens continuously. When the floating 3D entity says **Listening**, say a visible button name like “Settings” or “Click on Downloads.” Pilot looks in the active window automatically. If several controls match, answer with a tab name or a position like “the one on the right.”

The same WebGL entity you see in Presence mode floats at the top center of your screen. It contracts while listening and expands while speaking. A label shows the current task or confirmation. You can click through it. For a sensitive click such as **Close**, check the named target, then say **yes** or **no** or use the buttons in the app. Pilot also asks before using an uncertain match. If the window changes, repeat the button name.

Pilot moves the **real pointer**. Move the mouse yourself or press Escape twice during a run to interrupt. Click **Voice** to mute the microphone. Say **Pilot off** or click **PILOT ON** to exit. Voice returns to wake-word mode if it was already on, and turns off if Pilot started it.

| Try this | What happens |
|---|---|
| “Search” or “Click on the Search button” | Clicks a matching visible control in the active Windows app. |
| “Open a new tab” or “Open a new tab in Chrome” | Opens a browser tab and checks that the new tab is selected. |
| “Close this tab” | Names the current browser tab and asks for confirmation. Say “yes” to close it or “no” to keep it open. |
| “Search YouTube for guitar lessons in a new tab” | Opens a tab in the active browser and submits the search through a verified address field. |
| “Switch to the GitHub tab” or “next tab” | Selects a browser tab and checks the selection. |
| “Open the first result” | Names the visible link and asks before clicking. |
| “Point at Settings” then “Click it” | Rechecks the pointed control before using it. |
| “Read this page”, “Summarize this screen” or “What does this error mean?” | Reads visible text. A local model can explain it. |
| “Take me to privacy settings” | Suggests a visible control, asks before clicking, then checks the changed screen for the next step. |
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

Open the arrow beside **Voice**. **Whisper · English** means local Whisper is available. Clear, low-impact commands can finish earlier when the streaming recognizer agrees with its final transcript. To install the English weights on a new machine after installing the project dependencies, run `py -3.12 -m voice.whisper_stt --install` once and restart the app. The installer verifies a pinned model download. Recognition runs offline.

Vosk provides fast wake feedback and serves as the fallback when Whisper is unavailable. To enable it separately, extract `vosk-model-small-en-us-0.15` from the [Vosk model list](https://alphacephei.com/vosk/models) into `models/vosk-model-small-en-us` or set `MONDAY_VOSK_MODEL` in `.env`.

In **Microphone**, turn off Voice to change **Speech language**. English is the default. For **English (India)** and experimental **Hinglish**, install the optional local models once on a new machine.

```powershell
py -3.12 -m voice.stt --install-regional
py -3.12 -m voice.whisper_stt --install-multilingual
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
- **Run locally:** Core routing and the optional Ollama model run on your
  machine. Web search, browser speech recognition, and optional remote
  integrations may need a network connection.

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
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Start the desktop app:

   ```powershell
   py -3.12 app.py
   ```

   If the desktop window is unavailable, the same interface is served by the
   local API at `http://127.0.0.1:8000/app` by default. If another process is
   using that port, use the port printed at startup. Start the API directly with:

   ```powershell
   py -3.12 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```

   Interactive API documentation is at `http://127.0.0.1:8000/docs`.

For a terminal session instead, run `py -3.12 cli.py`.

## Configuration

The default app can be explored without adding API keys. Optional settings are
documented in [.env.example](.env.example). To customize them, copy the file
and edit `.env`:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Never commit `.env` or real credentials. Ollama is optional for local language
model assistance; remote model access and SMTP email require separate setup.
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
install every optional dependency. Local OCR also requires the Tesseract
executable. `GET /agent/capabilities` reports which packages, models, binaries,
and credentials are available.

## Security and privacy

- The core runtime and local model path can operate on-device.
- Online search, browser speech recognition, SMTP, and a configured remote model
  may send requests or data to their respective providers. Review integrations
  before using them with sensitive information.
- Approval-gated actions require an explicit confirmation; model output does
  not grant permission to execute a gated action.
- Action history is stored locally. Keep credentials in `.env`, which must not
  be committed.

See the [technical guide](docs/MONDAY_TECHNICAL.md#status--known-limitations) and
[product requirements](docs/MONDAY_PRD.md) for implementation details.

## Known limitations

- Browser speech recognition availability and connectivity depend on the
  browser and operating system.
- WhatsApp can open a chat with a message drafted; the user must press Send.
- Google People API and Outlook contacts integrations are present in code but
  inactive without their optional dependencies and setup.
- Meeting-audio capture and voice cloning are not implemented as working
  features.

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
- Samarth Sharma
- Shivansh Chandel

## Open Core Architecture & Licensing

The repository is distributed under the [Apache License 2.0](LICENSE), subject
to applicable third-party notices and licenses. The [OpenUltron components](core/pilot/SOURCES.md)
retain their attribution and license notices. The M.O.N.D.A.Y. name and brand
assets are addressed separately in [NOTICE](NOTICE); the software license does
not grant rights to use those marks.
