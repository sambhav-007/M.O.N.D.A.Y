# M.O.N.D.A.Y. capability status

Open `http://127.0.0.1:8000/status` while the app is running, using the port printed by the launcher. This page reads the actual skill registry and local inventory. Type `/status` in chat for a summary or use `GET /agent/capabilities` for JSON.

- **Installed** checks for a package, client, protocol handler or helper.
- **Configured** checks for local files, a service URL or credentials where applicable. A token file can be expired.
- **Reachable** is unknown until you select **Check connections** or use `GET /agent/capabilities?probe=true`. Only the configured Home Assistant API root and loopback Ollama model list are queried. The check never sends a message or changes a device.
- **Tested end to end** refers to this inventory run. Inventory alone never exercises an entire workflow. See the [Windows test log](../reports/windows_compatibility.md) for individual machine results.

## Desktop Pilot

Pilot resolves visible Windows accessibility controls and can use OCR for visible text. Try these while Pilot is active.

| Request | What happens |
| --- | --- |
| `/pilot goal privacy settings` or `/pilot do privacy settings` | Proposes a navigation step, requests approval and observes the changed controls before proposing another step. |
| `focus app spotify.exe then wait for Search then click Search` | Looks for an already-running process, waits up to 15 seconds for a matching control and checks it again before input. |
| `click Find then type project notes` | Requests text-entry permission first. Dictation consumes the rest of the utterance as text. |
| `the one on the right` | Resolves a pending choice when the position identifies one control. |

There is no fixed number of explicit steps or goal clicks. Repeated steps, changed focus, missing controls, blocked system windows, expired sessions or uncertain identity can still stop an operation. A changed screen alone cannot prove that the requested task succeeded. Move the mouse or press Escape twice to interrupt.

## Web research

`/web` ranks results, selects up to three distinct hosts, labels snippets and missing dates, and flags shared wording. Shared text may be syndicated. The [12-question development review](../reports/web_quality.md) found direct support for eight questions, all from one provider. Broad accuracy, freshness and independent corroboration remain open.

## Messaging

WhatsApp draft preparation uses the desktop deep link on Windows, with browser
fallback. An explicit `send WhatsApp now ...` request has a Tier-2 confirmation
path for the signed-in Windows desktop app. It requires UI Automation controls
that expose the approved number in the chat header, the exact draft and one Send button. A contact shown only by name may require manual sending. The browser fallback cannot send.
Seeing a message in the conversation is not proof that the recipient received
it. The runtime capability probe reports that this is implemented separately
from whether the desktop app is installed, signed in, or currently reachable.

Email can create local/API drafts and has a separate confirmed SMTP send path
when configured. Google People and Outlook contact lookup need their optional
dependencies and account setup.

## Smart home

The Home Assistant skill supports **lights, switches, fans, media players,
covers, and locks**. Supported actions are on/off for the first four, open,
close, and stop for covers, and lock/unlock for locks. Hub URL and token are
required. Set `MONDAY_HA_URL` and `MONDAY_HA_TOKEN` locally. For example, `turn on kitchen light` addresses `light.kitchen`. Check the target entity before approving. A successful response records service acceptance. Confirm final physical state in the hub. Dimming, thermostat changes, MQTT and vendor clouds have no adapter.

## Files and documents

`find a file called ...` does a capped metadata lookup. A document task can read individual files or recurse through a selected directory. `search all drives for return flight` asks for approval and searches local user folders, the working directory and accessible fixed-drive locations for a case-insensitive literal phrase. It supports TXT, Markdown, RST, CSV, JSON, log, PDF and DOCX files. Text is streamed and PDF and DOCX bodies use parsers. It counts all matches and displays at most 50 paths. `/stop` cancels a running request between files or text chunks. No persistent content index is built.

Hidden dot paths, links, reparse points, common system and credential locations and sensitive filenames are excluded. Exclusions are heuristics. Files with innocuous names may still contain private data. A large scan can take time, and image-only PDFs require separate OCR.

## Voice and vision

Microphone input uses sounddevice and needs device permission. Start with `start meeting recording` and confirm only with participant consent. A temporary WAV is closed and deleted after local transcription. `start meeting recording and keep audio` keeps a unique WAV in the user staging folder. `stop meeting recording` stops capture in the initiating conversation and returns extractive notes. `discard meeting recording` or `/stop` discards the active recording. There is no system-audio loopback, speaker identification or guarantee of complete transcription. Meetings use the local English Whisper model or Vosk. Long recordings and real microphones need separate validation.

Piper requires a package, ONNX model and matching JSON sidecar. The stored profile changes playback settings. Voice cloning remains disconnected. Windows OCR can locate visible words. Tesseract needs a separate executable and general scene descriptions need a configured vision model.

## API boundary

Use loopback only. HTTP routes check the peer, Host and browser origin. These checks do not authenticate other processes already running as local users. Six direct operations use a one-time session-bound confirmation. See the [endpoint and approval guide](API_APPROVALS.md).

## Legacy code and release state

The active runtime uses `core/skills_*.py` and `api/`. The top-level `routes/`
tree and legacy skill files are not part of the active registry; some reference
removed `codec_*` modules. `pyproject.toml` excludes those trees from package
discovery. A source-tree feature is not automatically a supported installed
feature: use the package/build check and runtime capability endpoint for the
target machine.

The installed CLI and desktop entry points are `monday` and `monday-desktop`. CI builds a wheel, installs it in a clean environment and runs `python -I scripts/check_install.py` using that environment. The test launches the terminal and desktop health check from a temporary directory, loads packaged models, checks the registry, API and UI assets and rejects legacy packages and credential files. Optional engines, browser binaries, accounts and speech models require their own setup.
