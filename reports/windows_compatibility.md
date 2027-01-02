# Windows compatibility log

These observations were collected on 2027-01-02 with the development environment on Windows 11 build 26300 and Python 3.14.10. Installations on other machines need their own checks.

| Windows and environment | Workflow | Result | Scope |
| --- | --- | --- | --- |
| 11, 26300, standard native controls | Pilot on an isolated Windows desktop | Pass | Found a real button, verified address-field checks, wrote and read multiline Unicode, refused an overwrite and checked the overlays. Mouse and keyboard input were suppressed. |
| 11, 26300, Windows OCR | Synthetic image | Pass | The helper located “Monday 42”. No screen was captured. |
| 11, 26300, sounddevice | Device enumeration | Pass | 15 logical inputs across MME, DirectSound, WASAPI and WDM-KS. These may include multiple entries for one physical input. |
| 11, 26300, Piper and faster-whisper | Speech round trip | Pass | Piper synthesized “Please open a new tab in the browser.” Whisper recovered the words from resampled 16 kHz PCM. |
| 11, 26300, Playwright Chromium headless 161.0.8219.4 | Local status page | Pass | Loaded the live registry with 79 entries, filtered WhatsApp and checked page width at 390 and 1280 pixels. Isolated browser profile. |
| 11, 26300, signed-in WhatsApp | Send and delivery | Unverified | Adapter tests used fake UI Automation controls. No external message was sent. |
| 11, 26300, physical microphone or remote meeting | Conversation and meeting accuracy | Unverified | No live microphone recording, loopback, headset or room-noise checks. |
| 11, 26300, real third-party windows | Multi-step Pilot | Unverified | Live Notepad tabs, browser toolbars, custom controls, DPI scaling and elevated windows need app-specific exercises. |
| Windows 10 and other Windows 11 builds | All of the above | Unverified | Repeat the checks with the Windows build, Python and app versions, display scale, accessibility settings, audio device and actual outcome. |

The optional speech test also exercised a battery-level question. In an initial run Vosk substituted one word in synthesized speech. The same audio was recognized correctly by Whisper. Completed PCM now uses local Whisper when available and falls back to Vosk. The Vosk-only engine can still make that substitution.

## Repeat the local checks

Use the same environment that starts the assistant. The first command enumerates devices and uses generated inputs. The second needs pywin32 and creates a separate Windows desktop. The last needs Playwright and its Chromium headless shell.

```powershell
python -m reports.windows_check
python -m reports.pilot_smoke
python -m reports.browser_check
```

Check the [capability guide](../docs/CAPABILITIES.md) for optional components. The compatibility log records specific runs. The status page checks the current process and has no persistent test history.
