# Local API approvals

Bind the server to loopback. Each HTTP request must have a loopback peer and Host. If the browser supplies an Origin it must match the local server. Cross-site and same-site fetches from another origin are rejected. WebSocket handlers also check the local boundary. Other programs running locally can issue HTTP requests. A local session cookie and confirmation challenge do not authenticate a person.

## Direct operations requiring a second request

| POST path | Operation |
| --- | --- |
| `/agent/computer/organize` | Organize files in the named directory |
| `/agent/computer/screenshot` | Save a screenshot |
| `/agent/memory/remember` | Persist a memory |
| `/agent/voice/train` | Update speech profile settings |
| `/agent/voice/toggle` | Change voice output |
| `/agent/voice/speak` | Speak provided text |

1. Submit the requested JSON and keep the HTTP-only `monday_session` cookie. The server returns HTTP 202 with `awaiting_write_approval`, `action` and `approval_id`. The operation has not run.
2. Show the action and the original values to the user. On rejection discard the ticket. On explicit approval repeat the same method, path and parsed body with the same cookie and the ticket in `X-Monday-Approval` within 120 seconds.
3. Check the resulting operation’s `success` field. An expired, mismatched or reused ticket returns 409. The server consumes the ticket before attempting the operation. After a connection failure inspect the result before requesting another change. Outstanding tickets are local to one server process. Too many pending requests return 429.

## Other paths

| Path or group | Behavior |
| --- | --- |
| `/agent/execute`, `/agent/stream`, `/agent/duplex` | Planner policy applies. Keep the conversation ID and cookie. Reply to the current prompt with the approval ID where supplied. A client-supplied `user_approved` flag cannot grant Tier 2. |
| `/agent/pilot/status`, `/agent/pilot/entity`, `/agent/voice/live` | Console controls or live audio. Pilot updates use the active session and token. These operations have their own checks. |
| `/agent/voice/listen`, `/agent/audio`, `/agent/voice/audio` | Explicit microphone, streamed PCM or speech synthesis requests. These have no second direct-write challenge. Request microphone access only after a user action. |
| `/agent/browser/search`, `/agent/document/summarize`, `/agent/memory/recall`, `/agent/capabilities` | Search, document reads, memory retrieval or inventory. Searches can contact providers. Only the optional inventory probe contacts configured services. |
| `/agent/self-model/verify` | Local Python syntax check. It may create bytecode caches. |
| Health, history, proactive suggestions, device enumeration, model diagnostics, UI assets | Local inspection or presentation. Treat history and device information as private. |

Run `python -m pytest tests/test_direct_api.py tests/test_api.py tests/test_realtime_integrations.py` for the boundary and confirmation tests. The direct-write tests use mocked workers. They check dispatch, ticket expiry, session mismatch, wrong endpoints, replay and altered values without modifying real files or playing audio. The HTTP boundary test enumerates the OpenAPI operations.
