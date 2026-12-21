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

Run `py -3.12 app.py` after [installing the dependencies](#install-on-windows). On Windows, select **PILOT** or say “Pilot mode. Add twelve and thirty.” You should see the cursor click through Calculator and check its display. Continue with “Now multiply seven by eight.” Pilot moves the **real pointer**. Move the mouse yourself, press Escape twice during a run, or use `/stop` to interrupt. Say “Pilot off” to exit.

| Try this | What happens |
|---|---|
| `show controls in Notepad` followed by `point at #2` | Pilot reads visible Windows controls and highlights one. You can say “click number two”. |
| `/pilot open Notepad and type "Hello from Monday"` | Checks for one blank editor and verifies the text. Leaves the tab unsaved. |
| `/pilot guide find the search box in Chrome` | A local model suggests a numbered target in an open browser. Clicking requires your command. |
| `/ask Compare SQLite and PostgreSQL in a two-row table` | Uses an installed local model. Follow up with “Which one should I use for a small app?” |
| `/brief` or `remind me to call Sam in 20 minutes` | Reads local calendar entries and timers, or saves a reminder. Keep MONDAY running for alerts. |
| `/models`, `/private on`, `/memories`, `/forget <key>`, `/new` | Checks model status or manages the conversation and saved facts. |

See [setup, examples and verification](reports/intelligence_upgrade.md) and [OpenUltron attribution](core/pilot/SOURCES.md).

## Product demo

A public video is not available yet. For a live, network-independent
walkthrough, see the [10-minute demo](DEMO.md).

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
[MONDAY_ACADEMIC.md](MONDAY_ACADEMIC.md). The implementation details are in
[MONDAY_TECHNICAL.md](MONDAY_TECHNICAL.md).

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
See the [technical configuration guide](MONDAY_TECHNICAL.md#quick-start) for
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

See the [technical guide](MONDAY_TECHNICAL.md#status--known-limitations) and
[product requirements](MONDAY_PRD.md) for implementation details.

## Known limitations

- Browser speech recognition availability and connectivity depend on the
  browser and operating system.
- WhatsApp can open a chat with a message drafted; the user must press Send.
- Google People API and Outlook contacts integrations are present in code but
  inactive without their optional dependencies and setup.
- Meeting-audio capture and voice cloning are not implemented as working
  features.

## Roadmap

See the [community roadmap](ROADMAP.md) for proposed priorities and ways to
shape them. Detailed implementation notes are preserved in
[ROADMAP_ENGINEERING.md](ROADMAP_ENGINEERING.md).

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup,
testing, and pull request guidance. Please report bugs and propose changes in
[GitHub Issues](https://github.com/sambhav-007/M.O.N.D.A.Y/issues).

## Contributors

- Siddhant Bhatia
- Sambhav Sehgal
- Samarth Sharma
- Shivansh Chandel

## License

The original MONDAY code has no declared project-wide license. The [OpenUltron components](core/pilot/SOURCES.md) retain their Apache 2.0 license and notice. Check the applicable terms before redistributing any portion of this repository.
