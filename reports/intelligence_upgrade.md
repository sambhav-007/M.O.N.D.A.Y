# Conversation and Windows Pilot

Implementation notes for the [intelligence plan](../docs/plans/INTELLIGENCE_PLAN.md) and [OpenUltron integration](../core/pilot/SOURCES.md). The earlier [routing probe](conversation_probe.md) records the baseline.

See the [capability guide](../docs/CAPABILITIES.md), [Windows compatibility log](windows_compatibility.md) and [web evidence review](web_quality.md) for current checks. Earlier evaluations below describe their original environments.

## Run locally

From the project directory, install dependencies in the Python environment you use for MONDAY, then start the desktop app.

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 app.py
```

Use `/models` to inspect the local model and hosted answer status. With Ollama serving the installed `llama3.2:3b` and `llama3.1:8b` tags, MONDAY prefers the 3B model. You can specify a separate installed answer model with `MONDAY_ANSWER_MODEL`. Switching models can introduce load delays. Pilot's direct controls, Calculator jobs, named reminders and local brief work without a model.

The launcher reserves port 8000 on loopback or chooses another available port when it is busy. The terminal prints the address.

## Pilot

Select **PILOT**, type `/pilot on` or, with Voice already on, say “Monday, Pilot mode.” The desktop console starts Voice if needed and listens without a wake word. The transparent 3D entity at the top center follows the microphone, task and confirmation states. An amber pointer follows the real mouse. **Move the mouse yourself or press Escape twice within a second to interrupt a run.** Say “Pilot off” or click **PILOT ON** to exit. Click **Voice** to mute while keeping Pilot available for typed commands.

Pilot uses a second Three.js camera on the live Presence scene. It draws a subset of the particles and links for clarity at small sizes. The local `/agent/pilot/entity` WebSocket requests up to 24 transparent 192 × 192 frames per second while Pilot is active. These frames contain only the rendered entity. Windows draws the status separately, keeps the overlay above other apps and lets clicks pass through. A native rotating particle field takes over if WebGL is unavailable or the browser stops sending frames.

The console reports microphone state to `/agent/pilot/status` on changes and every 25 seconds. This endpoint requires the same session cookie, conversation ID and active Pilot token. It cannot start Pilot. Closing the page asks the server to release the session and cancel a pending Pilot click. If disconnected, the server expires Pilot after five minutes without an update or a Pilot command.

Say the name you see in the active window, for example “Settings” or “Downloads”. Pilot reads the visible Windows accessibility tree when you speak. No setup command or screen labels are needed. You can also specify a control type, an app or a position. If two buttons have the same name, reply with the tab name, “the one on the right” or “cancel”. Choices expire after 45 seconds.

For a consequential control such as **Close**, Monday asks “Do you wish to continue?” and shows the control and its tab or window. Say **yes** or **no**, type a reply or use the buttons in either view. Approval applies to one click request. Pilot rechecks the window identity, title, control, containing tab when available and position before input. A replacement Pilot request cancels the pending click. If the target changes, repeat its name. A close transcription or a local model suggestion also requires confirmation. When a sequence needs clarification or approval, Pilot stops there. Give the remaining steps separately. Password fields, credential controls and restricted system windows stay blocked.

| Example | Result to expect |
|---|---|
| Pilot mode. Add twelve and thirty. | Opens or focuses Windows Calculator. Clicks Clear, 1, 2, +, 3, 0 and =. Reports 42 only after reading it from the display. |
| Now multiply 7 by 8. | Repeats the operation with 7 × 8 and checks for 56. |
| Open Notepad and type "Hello from Monday" | Types into a verified blank editor and checks its contents. Leaves it unsaved. |
| Settings | Clicks a unique matching control in the current app. |
| Open new tab | Opens a tab in the foreground browser. You can also say “open a new tab in Chrome”. |
| Close this tab | Asks for confirmation and checks the selected browser tab again. A different tab with the same title invalidates the approval. Closing the last tab can also close its window. |
| Click on the Downloads button in Chrome | Focuses the open Chrome window and looks for the button. |
| Click Search then type hello | Clicks Search and types in the focused field without pressing Enter. |
| Type "an example" into the search box | Checks for a matching edit field and enters one line. |
| Point at Settings | Moves the pointer to the control without clicking. |
| /pilot guide find the search box in Chrome | Uses the local model to suggest and point at a visible control. |
| Move cursor to 420 300 | Moves to a visible monitor coordinate. Coordinate clicks are unsupported. |

Pilot operates on the interactive Windows desktop. It can launch Calculator, Notepad, File Explorer, Settings and registered installations of Chrome, Edge, Firefox and VS Code. Open other applications yourself first. Pilot requires stable, visible Windows accessibility information. Unsupported controls, focus changes, ambiguous names, covering windows and changing coordinates can stop a run. Use Calculator's Standard mode. Calculator verification expects English display text and decimal points. The checks for sensitive labels, passwords and system consoles are conservative and incomplete. Review the exact target before approving. Keep private information out of the window and mute the microphone when others are speaking. A click receipt establishes input only. Calculator and the blank Notepad workflow also check the result.

### Guided Pilot

With Pilot active and the target app visible, use **“Take me to privacy settings”**, **“Help me find my invoices”** or **“Pilot goal change the wallpaper”**. Pilot tries visible control names and common menu paths first. For a less direct match, an installed Ollama model can suggest a visible next control. A second local check can reject an unrelated suggestion. Check each proposed step and say **yes** or **no**. Pilot reads the window again after each approved step and stops on a repeated step, unchanged controls, changed focus or expiry. The number of approved navigation steps is no longer fixed. A changed control list only shows that the interface changed. Check whether the requested setting actually took effect.

**“Read this page”** extracts visible text from the active window. For an explanation try **“What does this error mean?”** or **“On this page, when is the meeting?”** If a local answer is unavailable the console shows the excerpt. Treat summaries as interpretations. The reader cannot see text that is off screen. Screen text and button names are untrusted inputs and never become commands. Keep personal content out of view while using the reader, since the result is displayed and may be spoken.

When an explicit button request has no accessible match, Pilot can check the visible words in the foreground window with Windows OCR. It uses a PowerShell helper and passes a PNG through memory. It never saves the capture to a file. A visual click needs approval, a second matching position and a check after moving the pointer. Covering windows, missing Windows language support and script restrictions may prevent a match. Set `MONDAY_PILOT_OCR=off` to disable that fallback. **“Point at Settings”** then **“click it”** works for 45 seconds if the target stays in place.

Browser commands include **“next tab”**, **“switch to the GitHub tab”**, **“go back”**, **“open the first result”** and **“search YouTube for acoustic guitar lessons in a new tab”**. Positions count visible accessible links or items. Check the proposed result before approving. An explicit search sends the phrase to the site. Unqualified “search for” uses Google. Named search providers include YouTube, GitHub, Wikipedia, DuckDuckGo, Bing and Google. Outside a browser, a website request without a browser name goes to the Windows default handler. Address submission confirms input only. The site may redirect, prompt or fail to load.

To teach a routine, say **“Teach routine study”**, then **“open Chrome”**, **“open a new tab”** and **“finish teaching”** as separate requests. Try **“show routine study”**, **“run routine study”**, **“list routines”** or **“forget routine study”**. Say **“cancel teaching”** to discard the recording. Teaching keeps up to eight supported actions per routine and twelve routines in a Pilot session. These include app opens, new tabs, ordinary named button and menu clicks, and supported navigation keys. It skips dictation, search content, approval decisions, screenshots and raw pointer positions. Replay requires the same app and a unique control. It stops at an approval or changed target. Turning off Pilot, starting a new session or expiry clears access to the routines.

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
| `MONDAY_PILOT_OCR=off` | Disables Windows image-based text recognition. Accessible controls and page text still work. |
| `MONDAY_LLM_MODEL`, `MONDAY_ANSWER_MODEL`, `MONDAY_PREWARM=on` | Choose installed models. The desktop warms local speech and asks the installed local answer model for one discarded token using a fixed prompt. No conversation content is used. Set `MONDAY_PREWARM=off` to skip both. |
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

## Local voice and response time

Open the app with `py -3.12 app.py`. Background loading does not open a microphone. Voice is off until you select it. The console reports **Local** after receiving an audio frame. One console owns the microphone at a time. It sends partial and final text over loopback and keeps audio in memory. Executed commands follow the usual conversation and audit settings. Browser recognition is a separate Shift-click option and may use a network service.

The [OpenUltron desktop implementation](https://github.com/codeWithNitish01/OpenUltron/blob/ecba272097ad8c88c69c57ab8f876f6ad1618f75/src/ultron/ultron_desktop.py) uses two local faster-whisper models. Monday keeps Vosk for rapid wake previews when installed and uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for completed English commands. It decodes input audio after low-frequency noise reduction with CPU int8 inference, a five-candidate beam search, speech filtering and vocabulary hints. If the hinted transcript introduces Pilot and the preliminary decoder did not hear Pilot, Monday checks the audio again without hints. Unresolved conflicts cannot trigger Pilot. Voice mode and push-to-talk share this logic. Live commands keep audio in memory. The separate meeting workflow uses a temporary WAV with optional explicit retention.

After installing the dependencies, run `py -3.12 -m voice.whisper_stt --install` once. It verifies the pinned [English base model](https://huggingface.co/Systran/faster-whisper-base.en) files and skips matching local files. No download occurs during recognition. Use `MONDAY_WHISPER_MODEL` to specify an existing compatible local model directory. `MONDAY_STT=vosk` selects the lighter Vosk-only option. Vosk is also used if Whisper is missing or fails to load. Once Voice starts, the microphone panel and console show which engine is active.

Use the arrow beside **Voice** to select a microphone, check its level or change the pause. Turn off Voice and choose **Test phrase** to check how the selected input transcribes “Monday, Pilot mode” without dispatching a command. **Test volume** measures sound levels only and ends after eight seconds. Closing the dialog stops it early. Input selection and pause are stored in this browser for the current local address. An explicit selection overrides `MONDAY_MIC_DEVICE`. Select **Default microphone** to use the configured device or Windows default again. An unavailable selection must be replaced manually. The browser speech service uses its own device settings.

The input adapter requests 16 kHz mono first. On devices that require their native sample rate it converts frames to mono and resamples with SciPy outside the audio callback. A failed driver produces a visible error. Changing the driver entry for the same physical microphone can help. The picker shows the driver's default rate. A simulated 8 kHz replay preserved the wake word but distorted some Notepad requests. Prefer a 16 kHz or higher input where available.

The input uses 40 ms frames and up to 400 ms of lead-in. A stateful 90 Hz high-pass filter reduces low rumble. The adaptive noise floor helps with steady background sounds. Ordinary requests wait for 440 ms of quiet. A short list of low-impact commands can finish after 320 ms. The shortcut requires matching preliminary and final transcripts with at least 0.93 confidence for every word. Requests to enable Pilot, close tabs, type or approve always skip this shortcut. A fixed pause overrides the adaptive endpoint. For slower dictation try `MONDAY_VOICE_SILENCE_MS=700`. Shorter settings respond sooner but can split a sentence at a pause. The allowed range is 280–1100 ms. A continuous utterance is limited to 20 seconds. The local English model can mistake names, accents and short phrases. The wake word does not verify the speaker.

Live capture keeps draining the microphone while a single worker verifies the preceding request. For longer requests, it can start recognition after 200 ms of quiet and invalidate that pass if you continue speaking. Only final transcripts run. An overloaded stream reconnects instead of replaying a long backlog. Recognition time combines the detected pause and final decoding, excluding microphone buffering, network delivery, the planner, actions and playback.

The authenticated Pilot console can supply the foreground app name and up to eight known button or menu labels from a recent Pilot scan. Labels expire after 12 seconds. Edit fields, arbitrary page text and password controls cannot supply vocabulary. Local model answers can be read as successive complete sentences. Saying “stop speaking” silences playback without a wake word. An addressed follow-up question can interrupt a streaming answer. If it cannot take over within five seconds, Monday asks you to repeat it.

### Regional voice settings

Open **Voice → Microphone** while Voice is off. **English (India)** uses Indian vocabulary and, when installed, the Indian English acoustic model. **Hinglish** is experimental. It uses multilingual Whisper, a Hindi preview when installed and a second Hindi grammar check for common commands. Try “मंडे नया टैब खोलो”, “नीचे स्क्रॉल करो” or “टाइम क्या है”. Use **Test phrase** before operating the desktop. Short words, mixed-language requests and names are still difficult. Local recognition does not change the output language of the language model.

Run `py -3.12 -m voice.stt --install-regional` to install the [Vosk Indian English and Hindi models](https://alphacephei.com/vosk/models). Run `py -3.12 -m voice.whisper_stt --install-multilingual` to install [multilingual Whisper base](https://huggingface.co/Systran/faster-whisper-base). The installers check downloads against pinned hashes. Model weights stay outside Git. Use `MONDAY_VOSK_EN_IN`, `MONDAY_VOSK_HI_IN` or `MONDAY_WHISPER_MULTILINGUAL` for custom directories. Hinglish requires multilingual Whisper and `MONDAY_STT=auto`.

For the Notepad workflow, enable Pilot and leave one blank Notepad editor available. Ask “Monday, write a few lines about AI”, then “Monday, write this in Notepad”. The second turn bypasses generation and uses the last successful model reply from this conversation. Pilot can open Notepad if needed. It refuses a populated editor or ambiguous controls, checks the text after insertion and never saves the document. The limit is 4,000 characters. An existing session can be cleared with `/new`.

### Checks on Windows

Run `py -3.12 -m reports.pilot_smoke` with pywin32 installed to check UI Automation and overlays. The isolated desktop worker writes multiline Unicode into a native test editor, checks readback and verifies that a second write is blocked. It binds focus to the test worker, suppresses pointer movement and keyboard injection, and checks the top-center entity placement, click-through behavior and status transitions. This does not cover Windows 11 Notepad tab behavior.

Run `py -3.12 -m reports.voice_smoke` with a local model, Node.js and pytest installed. The script synthesizes 22 phrases with each English Windows SAPI voice at three rates, decodes them and runs the console's actual wake logic without sending commands. In the original Vosk-only baseline on David and Zira, 72 of 72 wake examples activated, 0 of 60 control examples activated, and all six Notepad follow-ups produced the intended request. The median endpoint delay was 440 ms of audio after the last frame above 100 RMS. These synthetic samples do not measure human recognition accuracy, device capture latency or real room noise.

Run `py -3.12 -m reports.voice_accuracy` for 40 synthetic phrases per voice and rate. Add `--paced` for a 16-phrase subset that uses the asynchronous worker with simulated microphone timing. Both checks use temporary audio and send no commands. On the same 240 English recordings, exact matches rose from 238 to 239. The final replay correctly transcribed 30 of 30 Pilot commands with zero Pilot substitutions on 30 similar-sounding phrases. The one miss was “read” for “write”. Vosk alone matched 203 of 240. The 46 fast-path results had a median of 351 ms including the pause. A separate paced run returned 16 of 16 correct transcripts. Some simple requests exceeded 500 ms across runs. The measured first token on three warm local model questions took 604–903 ms after submitting the text. In a separate replay through speech recognition and the warmed local answer model, the first generated text arrived 1.67 and 1.88 seconds after the last voiced frame. A repeat during the regression suite took 2.18 seconds to first text and 2.31 seconds to a speakable opening, while the full answer took 8.23 seconds. These measurements exclude the browser, the planner and audio playback. The two-second target is not consistent under load.

An exploratory test using 12 synthetic Hindi commands from the [Priyamvada voice](https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/priyamvada/medium) matched nine requested actions. It missed requests to open Chrome, go to the next tab and close a tab. No speech fixture or model file is included in Git. Test your own phrasing and microphone with **Test phrase**.

The earlier baseline below used a smaller test set. On this machine, 24 phrases spoken by two English Windows voices at three rates produced 144 recordings. The comparison ignores capitalization and punctuation, and normalizes “5”/“five”, “A I”/“AI” and “You Tube”/“YouTube”. It measures transcripts before browser command corrections.

| Local decoder | Exact transcripts | Exact Pilot requests | Pilot substitutions on 30 similar-sounding controls | Median final frame processing |
|---|---:|---:|---:|---:|
| Vosk | 116/144 | 27/30 | 0 | 28 ms |
| Vosk preview and Whisper final | 143/144 | 30/30 | 0 | 868 ms |

The remaining error was “read” for “write” in a fast synthetic writing request. The recognizer has no rule that converts “violet” into “Pilot”. The extra CPU time occurs after end-of-speech detection. These recordings do not measure accuracy on a particular speaker or microphone.

On this Windows machine, a private local `llama3.2:3b` request for “write few lines about ai” took 8.60 s on a cold run, including 6.15 s of model loading. After background loading, a separate run took 1.51 s to finish and 0.78 s to first token. A repeat took 0.91 s. These are individual planner timings excluding microphone, speech playback and desktop input. Startup, GPU contention, context and answer length affect them. MONDAY asks Ollama to keep the active model loaded for 15 minutes. A request during loading can still wait. The first user request keeps the 180-second model timeout even after background warmup. During one cold test, loading alone took 90 seconds and the previous 30-second timeout expired on the first question.
