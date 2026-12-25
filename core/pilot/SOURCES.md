# OpenUltron integration

MONDAY adapts code from [OpenUltron at 86bf7b6](https://github.com/codeWithNitish01/OpenUltron/tree/86bf7b6afbaef9d72c3f4f386b1641b72f919f28/src/ultron), Copyright 2026 Nitish. The source license and upstream attribution are included in [LICENSE](LICENSE) and [NOTICE](NOTICE). Keep them with redistributed copies. The upstream notice covers additional assets and models that this integration does not ship.

| OpenUltron path under `src/ultron` | MONDAY files and changes |
|---|---|
| `cursor_render.py` | [Cursor](cursor_render.py) with MONDAY colors and font fallbacks |
| `pilot_cursor.py` | [Two native overlays](pilot_cursor.py) with Win32 handle declarations, idle following, session-bound visibility and a [transparent WebGL entity](pilot_entity.py) in place of the upstream pill |
| `server/desktop_control.py` | [Window discovery, UI Automation, gliding, navigation and Unicode typing](desktop_control.py) with input checks, narrowed process matching, fresh target reads, runtime IDs, tab labels and masked typing feedback |
| `server/pilot_mode.py` | [Command grammar and emergency stop](commands.py) adapted to session-bound requests and mouse takeover |
| [`server/pilot_mode.py` at d19a920](https://github.com/codeWithNitish01/OpenUltron/blob/d19a92089a6ec4c4de5a1da877eb7b4536516308/src/ultron/server/pilot_mode.py) | [Pilot turn loop](pilot_mode.py) adapts the streamed line reader and interruption checks for local suggestions and explicit action sequences. [Stop watcher](commands.py) incorporates the updated Escape handling. |
| [`server/desktop_control.py` at d19a920](https://github.com/codeWithNitish01/OpenUltron/blob/d19a92089a6ec4c4de5a1da877eb7b4536516308/src/ultron/server/desktop_control.py) | [Spoken target selection](targets.py) builds on name matching in `_find` with control types, duplicate choices and approval of uncertain matches. |
| `server/assistant_tools.py` | [Time parsing, briefs, display controls and local vision](assistant_tools.py) integrated with MONDAY timers, calendar, public data and provider settings. The ordered-word echo check is ported to JavaScript in [the console](../../ui/index.html). |
| `ultron_desktop.py` | [Local voice stream](../../voice/live.py) adapts microphone pre-roll and adaptive silence thresholds to Vosk and a bounded PortAudio queue. |
| [`ultron_desktop.py` at ecba272](https://github.com/codeWithNitish01/OpenUltron/blob/ecba272097ad8c88c69c57ab8f876f6ad1618f75/src/ultron/ultron_desktop.py) | [Whisper command recognition](../../voice/whisper_stt.py) adapts the local CPU configuration, speech filtering, vocabulary prompt and beam search. MONDAY checks ambiguous Pilot requests separately. |
| `server/cloud_router.py` | [OpenAI-compatible streamed text](cloud_router.py) with fixed endpoints, explicit provider choice and cancellation |

[The coordinator](__init__.py) and [Windows backend](windows.py) connect these components to MONDAY's planner. The coordinator limits execution to explicit controls, supported Calculator jobs and text entry. A local model can suggest a visible control. A suggested click requires explicit approval and a fresh identity check. Existing MONDAY services handle speech, search, memory, contacts, email and permissions.

The upstream server, installer, voice identification models, avatar assets, remote messaging bridges and unattended site automation are outside this port.
