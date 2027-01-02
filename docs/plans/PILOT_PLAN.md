# Hands-free Windows Pilot

## Baseline and direction

Monday can already click a named accessible control, run a short sequence, open and close browser tabs, write a previous answer to a blank Notepad tab and verify Calculator output. A missed name can produce one local suggestion. Pilot currently loses the rest of a goal after that suggestion, has no visual fallback for inaccessible text and treats several navigation commands as button names.

This pass adapts [OpenUltron 06e1dd0](https://github.com/codeWithNitish01/OpenUltron/tree/06e1dd0d2c26399b07a61fc2ce688af0f75ad0f7), in particular the Windows Pilot feedback loop, active browser controls, local OCR and the teach-and-replay workflow. The scope is Monday's Windows desktop. Keep the existing continuous microphone, transparent entity, direct names, local inference and approval controls.

## Implementation order

1. **Navigation.** Recognize websites, explicit site searches, named and relative tabs, browser history and positions such as “the first link”. Prefer deterministic actions. Verify the browser and the address field before typing. Restrict navigation to user-requested destinations.
2. **Screen context.** Read and summarize visible text locally. Where accessibility names fail, look for exact visible words with Windows OCR. Require confirmation and check the same window and words again before a visual click. Support “click it” after pointing.
3. **Goals.** For requests like “take me to privacy settings”, use fresh visible candidates and recent actions to propose the next step. Re-read after approved actions. Bound attempts, stop on no progress, respect cancellation and distinguish reaching a visible target from verifying an effect.
4. **Routines.** Let the user teach and replay a named sequence of supported actions in the current Pilot session. Retain no recordings or credentials. Replay through the same target checks and approvals as a spoken command.
5. **Verification.** Cover phrase routing, duplicate and changing targets, untrusted page text, approvals, cancellation and privacy. Exercise native Windows controls, a disposable browser and local OCR separately. Publish examples and limits in Help and the guide.

## Definition of done

A common request works without a model round trip. An ambiguous or inferred action names its target before input. A changed screen cannot turn an old approval into a different click. No spoken control numbers, remote screen processing, global recording, or unattended replay are required.

## Execution record

All five steps were implemented and checked on Windows on 2026-12-25. The [runtime guide](reports/intelligence_upgrade.md#guided-pilot) describes supported phrases, fallback behavior and privacy controls. The [source map](core/pilot/SOURCES.md) identifies the upstream files and local changes.

| Check | Result |
|---|---|
| Pilot, voice, confirmation, conversation and API regression suites | 288 tests passed. FastAPI's test client emitted one dependency deprecation warning. |
| Windows native smoke test | Passed button discovery, address-field rejection, editor readback, overwrite protection and both overlays in an isolated desktop. |
| Disposable Chrome profile on a separate desktop | Selected tabs by name and relative position, read a local article independently of browser notices, identified the first link, honoured a refusal, and opened and closed a test tab. The address bar accepted a test URL without submitting it. |
| Windows OCR | Located “Account Settings” in a generated text sample using the in-memory PowerShell helper. |
| Local Ollama with llama3.2:3b | Proposed Billing for invoices, rejected an unrelated flight request on the same controls, and summarized a synthetic meeting change. These examples are spot checks. |
| Browser console | Simulated transcripts and desktop controls exercised two separate approvals, teaching, listing and exit. No live microphone, external search submission or interaction with personal tabs was used. |
