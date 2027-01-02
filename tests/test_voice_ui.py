"""Browser wake word, local stream, echo suppression and barge-in.

Rather than duplicate the logic in Python — which would test a copy and let the
shipped code drift away from it — this extracts the `Voice` object *from
index.html* and runs it under node. If it does not match what ships, the test
is not testing anything.

Skipped when node is unavailable. The app does not need node; only this test
does.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INDEX = PROJECT_ROOT / "ui" / "index.html"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)

# Minimal stand-ins for the three browser globals `Voice` touches. Anything more
# would be re-implementing a browser; anything less and it will not load.
#
# `speak()` is deliberately a no-op that never fires `onstart`. That models the
# real browser: `onstart` is asynchronous and arrives well after `speak()`
# returns, which is the gap `isTalking()` exists to cover.
PRELUDE = """
global.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
global.window = {
  SpeechSynthesisUtterance: global.SpeechSynthesisUtterance,
  speechSynthesis: {
    speaking: false,
    pending: false,
    speak(){},
    cancel(){ this.speaking = false; this.pending = false; },
  },
};
global.document = { getElementById: () => null };
global.getCommandInput = () => document.getElementById('cmd-input');
global.setEntityMode = () => {};
global.sendCommand = () => {};
"""


def _voice_source() -> str:
    """Lifts the `Voice` object verbatim out of the shipped HTML."""
    html = INDEX.read_text(encoding="utf-8")
    start = html.index("const Voice = {")
    end = html.index("const IDLE_CAPTION")
    return html[start:end].rstrip().rstrip(";")


def _run_js(script: str):
    source = f"{PRELUDE}\n{_voice_source()};\n{script}"
    # `encoding="utf-8"` is not optional: the extracted source carries the em
    # dashes and emoji from index.html's comments and captions, and Windows
    # would otherwise pipe it as cp1252 and fail before node sees it.
    proc = subprocess.run(
        ["node", "-"],
        input=source,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0, f"node failed:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _wake(*phrases):
    calls = ", ".join(f"Voice.afterWakeWord({json.dumps(p)})" for p in phrases)
    return _run_js(f"console.log(JSON.stringify([{calls}]))")


# ── Wake word ────────────────────────────────────────────────────────────────
def test_the_wake_phrase_is_consumed_and_the_command_is_not():
    assert _wake(
        "monday",
        "monday open gmail",
        "monday battery",
        "monday set volume to 40",
        "mon day open gmail",
        "mundy battery",
    ) == ["", "open gmail", "battery", "set volume to 40", "open gmail", "battery"]


def test_a_lower_ranked_speech_alternative_can_match_the_wake_word():
    assert _run_js(r'''
        const input = { value: '' };
        const commands = [];
        global.document = { getElementById: id => id === 'cmd-input' ? input : null };
        global.sendCommand = () => commands.push(input.value);
        const result = Object.assign([
          { transcript: 'one day open gmail' },
          { transcript: 'Monday open gmail' },
        ], { isFinal: true });

        Voice.live = true;
        Voice.onResult({ resultIndex: 0, results: [result] });
        console.log(JSON.stringify(commands));
    ''') == ['open gmail']


def test_the_name_is_the_wake_phrase_with_or_without_a_greeting():
    assert _wake(
        "hi to monday",
        "hello to monday battery",
        "hey to monday what time is it",
    ) == ["", "battery", "what time is it"]


def test_apostrophes_survive_the_wake_word():
    """
    The regression this exists for. The first version flattened punctuation to
    spaces before searching *and returned the flattened string*, so "hey monday
    what's the time" became "what s the time" — which matches no skill pattern,
    because those are written with the apostrophe ("what's my name",
    "papa's number"). The command is now sliced out of the original text.
    """
    assert _wake(
        "Hey Monday, what's the time",
        "okay monday what's my name",
        "hey monday what's papa's number",
    ) == ["what's the time", "what's my name", "what's papa's number"]


def test_case_survives_the_wake_word():
    """Proper nouns reach the handler as typed — "message Shivansh", not "shivansh"."""
    assert _wake("hey monday message Shivansh hello") == ["message Shivansh hello"]


def test_mishearings_still_wake_it():
    """
    Speech recognition mangles the greeting constantly, and a wake word that
    misses is a feature that does not work. These are real transcriptions.
    """
    assert _wake(
        "Heyy Monday open gmail",
        "hay munday battery",
        "hey mondey proactive",
        "helloo monday health",
        "monday what's my name",          # greeting clipped off entirely
    ) == ["open gmail", "battery", "proactive", "health", "what's my name"]


def test_interim_wake_arms_immediately_without_running_the_final_wake_as_a_command():
        assert _run_js(r'''
            global.setTimeout = () => 1;
            global.clearTimeout = () => {};
            const input = { value: '' };
            const commands = [];
            global.document = { getElementById: id => id === 'cmd-input' ? input : null };
            global.sendCommand = () => commands.push(input.value);
            const result = (transcript, isFinal) => Object.assign([{ transcript }], { isFinal });

            Voice.live = true;
            Voice.onResult({ resultIndex: 0, results: [result('Monday', false)] });
            const armedOnInterim = Voice.awake;
            Voice.onResult({ resultIndex: 0, results: [result('Monday', true)] });
            const ignoredDuplicateWake = commands.length === 0 && Voice.awake;
            Voice.onResult({ resultIndex: 0, results: [result('what time is it', true)] });

            console.log(JSON.stringify([armedOnInterim, ignoredDuplicateWake, commands, Voice.awake]));
        ''') == [True, True, ['what time is it'], False]


def test_interim_wake_and_command_in_one_final_transcript_runs_only_the_command():
        assert _run_js(r'''
            global.setTimeout = () => 1;
            global.clearTimeout = () => {};
            const input = { value: '' };
            const commands = [];
            global.document = { getElementById: id => id === 'cmd-input' ? input : null };
            global.sendCommand = () => commands.push(input.value);
            const result = (transcript, isFinal) => Object.assign([{ transcript }], { isFinal });

            Voice.live = true;
            Voice.onResult({ resultIndex: 0, results: [result('Monday', false)] });
            Voice.onResult({ resultIndex: 0, results: [result('Monday, battery', true)] });
            console.log(JSON.stringify([commands, Voice.awake]));
        ''') == [['battery'], False]


def test_backend_followup_reply_is_accepted_without_another_wake_word():
    assert _run_js(r'''
        const input = { value: '' };
        const commands = [];
        global.document = { getElementById: id => id === 'cmd-input' ? input : null };
        global.sendCommand = () => commands.push(input.value);

        Voice.live = true;
        Voice.expectReply({ pending_clarification: true });
        Voice.onResult({
          resultIndex: 0,
          results: [Object.assign([{ transcript: 'Quarterly update' }], { isFinal: true })],
        });
        console.log(JSON.stringify([commands, Voice.awaitingReply]));
    ''') == [['Quarterly update'], False]


def test_voice_stays_in_listening_state_while_waiting_for_a_followup():
    assert _run_js(r'''
        global.setEntityMode = mode => { global.mode = mode; };
        const caption = { innerText: '' };
        global.document = { getElementById: id => id === 'presence-caption' ? caption : null };

        Voice.live = true;
        Voice.expectReply({ awaiting_tier2_approval: true });
        Voice.idle();
        console.log(JSON.stringify([global.mode, caption.innerText]));
    ''') == ['listening', '🎙️ "Listening for your reply..."']


def test_microphone_start_failure_is_visible_and_does_not_claim_voice_is_on():
    assert _run_js(r'''
        global.setTimeout = () => 1;
        global.clearTimeout = () => {};
        const elements = {
          'live-btn': { dataset: {}, classList: { add() {} } },
          'live-dot': { style: {} },
          'live-btn-text': { innerText: '' },
          'voice-status': { innerText: '' },
          'presence-caption': { innerText: '' },
        };
        global.document = { getElementById: id => elements[id] || null };
        window.SpeechRecognition = class {
          start() { throw Object.assign(new Error('blocked'), { name: 'NotAllowedError' }); }
        };

        Voice.init();
        Voice.toggleLive();
        console.log(JSON.stringify([
          Voice.live,
          elements['live-btn-text'].innerText,
          elements['voice-status'].innerText,
          elements['presence-caption'].innerText,
        ]));
    ''') == [
        False,
        'VOICE: OFF',
        'Off',
        '🎙️ "Microphone blocked — allow access, then turn Voice on again."',
    ]


def test_voice_is_reported_on_only_after_recognition_starts():
    assert _run_js(r'''
        const elements = {
          'live-btn': { dataset: {}, classList: { add() {} } },
          'live-dot': { style: {} },
          'live-btn-text': { innerText: '' },
          'voice-status': { innerText: '' },
          'presence-caption': { innerText: '' },
        };
        global.document = { getElementById: id => elements[id] || null };
        window.SpeechRecognition = class {
          start() { this.onstart(); }
        };

        Voice.init();
        Voice.toggleLive();
        console.log(JSON.stringify([
          elements['live-btn-text'].innerText,
          elements['voice-status'].innerText,
        ]));
    ''') == ['VOICE: ON', 'On']


def test_voice_command_uses_the_currently_selected_input():
    assert _run_js(r'''
        const inputs = { console: { value: '' } };
        const commands = [];
        global.getCommandInput = () => inputs.console;
        global.sendCommand = () => commands.push(inputs.console.value);
        Voice.run('battery');
        console.log(JSON.stringify(commands));
    ''') == ['battery']


def test_browser_failure_never_silently_switches_to_remote_polling():
    assert _run_js(r'''
        global.setTimeout = () => 1;
        global.clearTimeout = () => {};
        const elements = {
          'live-btn': { dataset: {}, classList: { add() {} } },
          'live-dot': { style: {} },
          'live-btn-text': { innerText: '' },
          'voice-status': { innerText: '' },
          'presence-caption': { innerText: '' },
        };
        global.document = { getElementById: id => elements[id] || null };
        global.fetch = () => new Promise(() => {});
        window.SpeechRecognition = class {
          start() { this.onstart(); }
          stop() {}
        };

        Voice.init();
        Voice.toggleLive();
        Voice.onError({ error: 'network' });
        console.log(JSON.stringify([
          Voice.live,
          elements['live-btn-text'].innerText,
          elements['voice-status'].innerText,
          elements['presence-caption'].innerText,
        ]));
    ''') == [
        False,
        'VOICE: OFF',
        'Off',
        '🎙️ "Speech recognition service is unavailable — check your connection and retry."',
    ]


def test_offline_transcript_is_processed_as_a_wake_word_result():
    assert _run_js(r'''
        global.setTimeout = () => 1;
        global.clearTimeout = () => {};
        const input = { value: '' };
        const commands = [];
        global.document = { getElementById: id => id === 'cmd-input' ? input : null };
        global.sendCommand = () => commands.push(input.value);

        Voice.live = true;
        Voice.processOfflineTranscript('Monday battery');
        console.log(JSON.stringify(commands));
    ''') == ['battery']


def test_speech_not_addressed_to_monday_is_ignored():
    """
    The point of a wake word. Always-on listening that acts on everything is
    unusable in a room with other people in it.
    """
    assert _wake(
        "what time is it",
        "I'll see you on Tuesday then",
        "no I told him the deadline was friday",
    ) == [None, None, None]


# ── Echo suppression ─────────────────────────────────────────────────────────
def test_monday_does_not_interrupt_itself():
    """
    The microphone hears the speakers. Without this the assistant barges in on
    its own voice and cuts every reply off after three words.
    """
    assert _run_js("""
      Voice.lastSpoken = "Your name is Sambhav Sehgal.";
      console.log(JSON.stringify([
        Voice.isEcho("your name is sambhav"),
        Voice.isEcho("name is sambhav sehgal"),
        Voice.isEcho("stop, open gmail instead")
      ]));
    """) == [True, True, False]


def test_nothing_is_an_echo_when_nothing_is_being_said():
    assert _run_js("""
      Voice.lastSpoken = "";
      console.log(JSON.stringify(Voice.isEcho("anything at all")));
    """) is False


# ── Barge-in ─────────────────────────────────────────────────────────────────
def test_speaking_over_monday_stops_it():
    """
    Barge-in runs on *interim* results — text that arrives while the user is
    still mid-word. Waiting for a final result would be far too late to feel
    like an interruption.
    """
    assert _run_js("""
      Voice.speaking = true;
      Voice.lastSpoken = "Found five web search results for YouTube.";
      const stopped = Voice.maybeBargeIn("actually stop");
      console.log(JSON.stringify([stopped, Voice.speaking]));
    """) == [True, False]


def test_barge_in_works_before_the_voice_has_actually_started():
    """
    `speaking` used to be set in the utterance's `onstart`, which is
    asynchronous — a hundred milliseconds or more after `speak()` returns.
    Interrupting inside that gap did nothing, so barging in the instant a reply
    arrived, which is the most natural moment to do it, was precisely when it
    failed. Verified against a real `speechSynthesis` in a browser; here the
    stub reproduces the ordering.
    """
    assert _run_js("""
      Voice.speak("A long sentence we intend to interrupt part way through.");
      const talkingRightAway = Voice.isTalking();   // before onstart fires
      const cancelled = Voice.maybeBargeIn("stop talking please");
      console.log(JSON.stringify([talkingRightAway, cancelled, Voice.speaking]));
    """) == [True, True, False]


def test_its_own_voice_does_not_trigger_barge_in():
    assert _run_js("""
      Voice.speaking = true;
      Voice.lastSpoken = "Found five web search results for YouTube.";
      console.log(JSON.stringify(Voice.maybeBargeIn("found five web search")));
    """) is False


def test_a_cough_does_not_trigger_barge_in():
    assert _run_js("""
      Voice.speaking = true; Voice.lastSpoken = "x";
      console.log(JSON.stringify(Voice.maybeBargeIn("uh")));
    """) is False


def test_nothing_to_stop_when_silent():
    assert _run_js("""
      Voice.speaking = false;
      console.log(JSON.stringify(Voice.maybeBargeIn("hello there")));
    """) is False


# ── Wiring ───────────────────────────────────────────────────────────────────
def test_the_ui_speaks_the_short_form_not_the_message():
    """
    `execution_result.speech` is what `core/speech.py` decided to say;
    `.message` is what belongs on screen. Passing `.message` to the synthesiser
    is what had it reading a whole scraped search result aloud, and reciting a
    Tier-2 prompt including "can't be undone · est. 1s".
    """
    html = INDEX.read_text(encoding="utf-8")
    assert "exec.speech || msg" in html
    assert "speakText(msg)" not in html, "the UI is speaking the on-screen text again"


def test_the_ui_prefers_a_natural_voice_and_human_pacing():
    html = INDEX.read_text(encoding="utf-8")
    assert "Microsoft Guy Online (Natural)" in html
    assert "Microsoft David Desktop - English (United States)" in html
    assert "u.rate = 0.9" in html
    assert "u.pitch = 0.92" in html


def test_the_ui_chooses_a_male_english_voice_without_leaving_local_audio():
    assert _run_js(r"""
        Voice.voices = [
          {name:'Microsoft Zira Desktop', lang:'en-US', localService:true},
          {name:'Microsoft Guy Online (Natural) - English (United States)', lang:'en-US', localService:false},
          {name:'Microsoft David Desktop - English (United States)', lang:'en-US', localService:true},
        ];
        Voice.local = true;
        const local = Voice.selectVoice('Hello');
        Voice.local = false;
        const natural = Voice.selectVoice('Hello');
        Voice.speak('Hello there.');
        console.log(JSON.stringify([local.name, natural.name, Voice.utterance.rate, Voice.utterance.pitch]));
    """) == [
        "Microsoft David Desktop - English (United States)",
        "Microsoft Guy Online (Natural) - English (United States)",
        0.9,
        0.92,
    ]


def test_the_ui_uses_local_neural_audio_when_available():
    assert _run_js(r"""
        (async () => {
          const requests = [], played = [];
          global.fetch = async (url, options) => {
            requests.push([url, options]);
            return {ok:true, blob:async () => ({})};
          };
          URL.createObjectURL = () => 'blob:local-voice';
          URL.revokeObjectURL = () => {};
          global.Audio = class {
            constructor(src) { this.src = src; }
            play() { played.push(this.src); return Promise.resolve(); }
            pause() {}
            removeAttribute() {}
          };
          Voice.neuralVoice = true;
          Voice.speak('Hello from Monday.');
          await new Promise(resolve => setImmediate(resolve));
          console.log(JSON.stringify([
            requests[0][0], JSON.parse(requests[0][1].body).text, played,
            Voice.audio.src, Voice.speaking
          ]));
        })();
    """) == [
        "/agent/voice/audio",
        "Hello from Monday.",
        ["blob:local-voice"],
        "blob:local-voice",
        True,
    ]


def test_the_ui_speaks_sentence_chunks_with_turn_taking_pauses():
    html = INDEX.read_text(encoding="utf-8")
    assert "speechQueue" in html
    assert "speakNextSentence" in html
    assert "sentence.endsWith('?') ? 180 : 110" in html


def test_multiline_results_preserve_help_menu_formatting():
    html = INDEX.read_text(encoding="utf-8")
    assert 'class="whitespace-pre-wrap break-words"' in html


def test_presence_mode_shows_and_keeps_the_completed_response():
    html = INDEX.read_text(encoding="utf-8")
    assert 'id="presence-result-panel"' in html
    assert 'id="presence-result"' in html
    assert "showPresenceResult(msg);" in html
    assert "showPresenceResult(note);" in html


def test_recognition_is_continuous_with_interim_results():
    """
    Both are required. `continuous` keeps the session alive between utterances;
    `interimResults` is what makes barge-in possible at all.
    """
    html = INDEX.read_text(encoding="utf-8")
    assert "rec.continuous = true" in html
    assert "rec.interimResults = true" in html
    assert "rec.maxAlternatives = 5" in html


def test_voice_initializes_before_optional_webgl_entity():
    html = INDEX.read_text(encoding="utf-8")
    onload = html.split("window.onload = function() {", 1)[1].split("};", 1)[0]
    assert onload.index("Voice.init()") < onload.index("init3D()")
    assert "console.error('The 3D entity could not be initialized:'" in onload


def test_local_voice_without_browser_recognition_handles_split_speech_and_shutdown():
    assert _run_js(r'''
        const IDLE_CAPTION = '';
        const elements = {'live-btn': {dataset: {}}, 'live-dot': {style:{}},
                          'live-btn-text': {}, 'cmd-input': {value:'draft'}};
        document.getElementById = id => elements[id];
        const commands = [];
        global.sendCommand = () => commands.push(getCommandInput().value);
        window.location = new URL("http://127.0.0.1:8000/app");
        window.WebSocket = class {
            constructor(url){this.url = url.href;}
            send(value){this.started = value;}
            close(){this.closed = true; this.onclose();}
            emit(type, text){this.onmessage({data: JSON.stringify({type, text})});}
        };
        Voice.init();
        Voice.toggleLive();
        const socket = Voice.socket;
        socket.onopen();
        const before = elements['live-btn-text'].innerText;
        socket.emit("ready");
        const ready = elements['live-btn-text'].innerText;
        socket.emit("partial", "monday");
        socket.emit("final", "money");
        socket.emit("final", "we should meet on monday");
        socket.emit("final", "monday");
        socket.emit("final", "right this in notepad");
        socket.emit("final", "Monday right a few lines about AI");
        Voice.toggleLive();
        socket.emit("final", "Monday battery");
        console.log(JSON.stringify([socket.url, socket.started, before, ready, commands,
            getCommandInput().value, socket.closed, Voice.live, Voice.awake]));
    ''') == ["ws://127.0.0.1:8000/agent/voice/live", "start", "VOICE: STARTING", "VOICE: LOCAL",
             ["write this in Notepad", "write a few lines about AI"], "draft", True, False, False]


def test_weekdays_and_unrelated_speech_do_not_trigger_commands():
    assert _wake("meet on Monday", "good Monday morning", "today is Monday afternoon",
                 "money", "one day") == [None] * 5


def test_interim_violet_is_not_run_and_final_pilot_is_sent_once():
    assert _run_js(r'''
        const commands = [];
        const input = {value:''};
        global.getCommandInput = () => input;
        global.sendCommand = () => commands.push(input.value);
        global.setTimeout = () => 1;
        Voice.live = true;
        Voice.engine = 'whisper';
        Voice.processOfflineTranscript('Monday Violet mode', false);
        Voice.processOfflineTranscript('Monday, Pilot mode');
        Voice.processOfflineTranscript('Monday, Violet mode');
        Voice.processOfflineTranscript('Monday, show me violet flowers');
        console.log(JSON.stringify(commands));
    ''') == ["Pilot mode", "show me violet flowers"]


def test_spoken_preview_continues_once_and_stays_stopped_after_interrupt():
    assert _run_js(r'''
        const heard = [];
        window.speechSynthesis.speak = u => heard.push(u.text);
        const first = 'A stack is last in first out';
        const whole = first + '. A queue is first in first out.';
        Voice.speak(first);
        let preview = {text: first, utterance: Voice.utterance};
        Voice.finishReply(whole, preview);
        Voice.speakNextSentence();
        Voice.speak(first);
        preview = {text: first, utterance: Voice.utterance};
        Voice.stopSpeaking();
        preview.utterance.onstart();
        Voice.finishReply(whole, preview);
        console.log(JSON.stringify([heard, Voice.speaking, Voice.speechQueue]));
    ''') == [["A stack is last in first out", "A queue is first in first out.",
              "A stack is last in first out"], False, []]


def test_pilot_keeps_listening_without_wake_word_and_accepts_a_decision_only_when_pending():
    assert _run_js(r'''
        const IDLE_CAPTION = '';
        const input = {value: 'draft'};
        global.getCommandInput = () => input;
        const commands = [];
        global.sendCommand = () => commands.push(input.value);
        window.location = new URL("http://127.0.0.1:8000/app");
        window.WebSocket = class {
            close(){this.closed = true; this.onclose();}
            emit(type,text){this.onmessage({data: JSON.stringify({type,text})});}
        };
        Voice.init();
        Voice.setPilot(true);
        const socket = Voice.socket;
        socket.emit('ready');
        socket.emit('partial', 'click number eight');
        socket.emit('final', 'show controls');
        socket.emit('final', 'click number nine');
        socket.emit('final', 'yes');
        Voice.expectReply({awaiting_tier2_approval:true});
        Voice.speak('Click number nine, Close in Lesson one. Do you wish to continue?');
        Voice.stopSpeaking();
        socket.emit('final','Do you wish to continue?');
        socket.emit('final','yes');
        Voice.expectReply({});
        socket.emit('final','click number sixty-four');
        socket.emit('final','pilot off');
        Voice.setPilot(false);
        socket.emit('final','click number two');
        console.log(JSON.stringify([commands, socket.closed, Voice.live, Voice.pilot, input.value]));
    ''') == [["show controls", "click number nine", "yes", "click number sixty-four", "pilot off"],
             True, False, False, "draft"]


def test_pilot_off_restores_wake_word_when_voice_was_already_active():
    assert _run_js(r'''
        const IDLE_CAPTION = '';
        const commands = [];
        Voice.run = text => commands.push(text);
        Voice.live = Voice.recognizing = true;
        Voice.setPilot(true);
        Voice.processOfflineTranscript('show controls');
        Voice.setPilot(false);
        Voice.processOfflineTranscript('show controls');
        Voice.processOfflineTranscript('Monday, what time is it');
        console.log(JSON.stringify([commands, Voice.live, Voice.awake]));
    ''') == [["show controls", "what time is it"], True, False]


def test_pilot_spoken_names_and_short_answers_survive_the_choice_prompt():
    assert _run_js(r"""
        const IDLE_CAPTION = '';
        const commands = [];
        Voice.live = Voice.recognizing = true;
        Voice.setPilot(true);
        Voice.run = text => commands.push(text);
        Voice.processOfflineTranscript('Settings');
        Voice.processOfflineTranscript('click on Next');
        Voice.expectReply({pending_clarification:true, pilot_choice:true});
        Voice.speak('Which Next do you mean? Left or right?');
        Voice.stopSpeaking();
        Voice.processOfflineTranscript('Which Next do you mean? Left or right?');
        Voice.processOfflineTranscript('right');
        console.log(JSON.stringify(commands));
    """) == ["Settings", "click on Next", "right"]


def test_pilot_new_tab_and_close_this_tab_are_distinct_voice_turns():
    assert _run_js(r"""
        const IDLE_CAPTION = '';
        const commands = [];
        Voice.live = Voice.recognizing = true;
        Voice.run = text => commands.push(text);
        Voice.setPilot(true);
        Voice.processOfflineTranscript('open new tab');
        Voice.speak('Opened a new tab.');
        Voice.stopSpeaking();
        Voice.processOfflineTranscript('close this tab');
        Voice.expectReply({awaiting_tier2_approval:true});
        Voice.speak('Close the tab New Tab? Do you wish to continue?');
        Voice.stopSpeaking();
        Voice.processOfflineTranscript('yes');
        console.log(JSON.stringify(commands));
    """) == ["open new tab", "close this tab", "yes"]


def test_voice_silence_without_wake_word_only_interrupts_playback():
    assert _run_js(r"""
        const calls = [];
        Voice.run = text => calls.push(text);
        Voice.live = true;
        Voice.speak('Here is a long answer about computer science.');
        Voice.processOfflineTranscript('stop speaking', false);
        const immediately = Voice.isTalking();
        Voice.processOfflineTranscript('stop speaking', true);
        Voice.processOfflineTranscript('open calculator', true);
        console.log(JSON.stringify([immediately, calls, Voice.awake]));
    """) == [False, [], False]


def test_cumulative_streams_do_not_repeat_or_restart_after_barge_in():
    assert _run_js(r"""
        const heard = [];
        window.speechSynthesis.speak = u => heard.push(u.text);
        let preview = Voice.streamReply('First answer', null);
        preview = Voice.streamReply('First answer. Second sentence', preview);
        Voice.speakNextSentence();
        Voice.stopSpeaking();
        preview = Voice.streamReply('First answer. Second sentence. Third', preview);
        Voice.finishReply('First answer. Second sentence. Third. Fourth', preview);
        console.log(JSON.stringify([heard, Voice.speechQueue, Voice.isTalking()]));
    """) == [['First answer', 'Second sentence'], [], False]


def test_regional_voice_and_hindi_echo():
    assert _run_js(r"""
        Voice.language = 'en-IN';
        Voice.local = true;
        Voice.voices = ['en-US', 'en-IN', 'hi-IN'].map(lang => ({lang, localService:true}));
        Voice.speak('अभी कितने बजे हैं');
        console.log(JSON.stringify([Voice.selectVoice('Welcome').lang, Voice.utterance.voice.lang,
                                    Voice.isEcho('कितने बजे'), Voice.isEcho('नया टैब')]));
    """) == ['en-IN', 'hi-IN', True, False]


def test_only_a_question_can_replace_a_streaming_answer():
    assert _run_js(r"""
        let sending = true, stops = 0;
        async function stopReply() { stops++; }
        Voice.live = true;
        Voice.pilot = true;
        Voice.streamReply('A long answer has started', null);
        Voice.run('click settings');
        const click = Voice.followUp;
        Voice.run('what is the time');
        console.log(JSON.stringify([click, Voice.followUp.command, stops, Voice.isTalking()]));
    """) == [None, "what is the time", 1, False]
