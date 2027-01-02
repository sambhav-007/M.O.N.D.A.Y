"""WhatsApp parsing and safe app/browser message preparation."""

from __future__ import annotations

import sys

import pytest

from agents.comms_agent import CommunicationAgent
from core.planner import MasterPlanner
from core.security import TIER_2_ACTIONS, TIER_2_IMPLEMENTED, classify_action_risk


@pytest.fixture(scope="module")
def planner():
    p = MasterPlanner()
    p.enable_voice = False
    return p


@pytest.fixture(autouse=True)
def stub_whatsapp(planner, monkeypatch):
    """Never open the real app. Records what would have happened."""
    planner.pending_clarification = None
    calls = {"opened": [], "sent": []}

    monkeypatch.setattr(
        planner.comms_agent, "open_whatsapp_chat",
        lambda phone, text="": calls["opened"].append((phone, text)) or {
            "success": True, "phone": phone, "text": text,
            "message_sent": False, "message": f"opened +{phone}", "opened_in": "WhatsApp desktop",
        },
    )
    monkeypatch.setitem(planner._tier2_executors, "send_whatsapp",
                        lambda **kw: calls["sent"].append(kw) or {"success": True, "message": "submitted"})
    yield calls
    planner.pending_clarification = None


def _exec(res):
    return res["execution_result"]


# ── Phone normalisation ──────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("+919876543210", "919876543210"),
        ("+91 98765 43210", "919876543210"),
        ("919876543210", "919876543210"),
        ("+1 (555) 123-4567", "15551234567"),
    ],
)
def test_normalise_phone_accepts_real_numbers(raw, expected):
    assert CommunicationAgent.normalise_phone(raw) == expected


@pytest.mark.parametrize("raw", ["bhumi", "12345", "", "not a number", None])
def test_normalise_phone_rejects_non_numbers(raw):
    assert CommunicationAgent.normalise_phone(raw) is None


@pytest.mark.parametrize(
    "prose",
    [
        "+919876543210 saying hello there",
        "call me at +919876543210 tomorrow",
        "order 12345678 shipped",
        "user said message +919876543210 saying hi",
    ],
)
def test_normalise_phone_rejects_prose_containing_a_number(prose):
    """
    The number-from-prose bug. normalise_phone used to strip every non-digit and
    treat the residue as a phone number, so a stored sentence became a valid
    recipient — that is how a chat was once opened with a number the user never
    typed.
    """
    assert CommunicationAgent.normalise_phone(prose) is None


# ── Default country code ─────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("9876543210", "919876543210"),      # bare national mobile
        ("98765 43210", "919876543210"),     # spaced
        ("09876543210", "919876543210"),     # trunk prefix
        ("919876543210", "919876543210"),    # already carries the code
        ("+ 919 876 543 210", "919876543210"),  # space after the +
    ],
)
def test_missing_country_code_defaults_to_91(raw, expected):
    assert CommunicationAgent.normalise_phone(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "79828 0245",       # 9 digits — opened a chat with "+798280245"
        "+ 9199 662 4322",  # 11 digits, cannot be a real +91 number
        "12345",
        "987654321",        # 9 digits
        "98765432101",      # 11 digits, no trunk zero
    ],
)
def test_malformed_numbers_are_rejected_not_guessed(raw):
    assert CommunicationAgent.normalise_phone(raw) is None


def test_other_country_codes_still_work():
    assert CommunicationAgent.normalise_phone("+1 555 123 4567") == "15551234567"


def test_extract_phone_is_the_deliberate_prose_search():
    assert CommunicationAgent.extract_phone("her number is +91 98765 43210") == "919876543210"
    # Requires an explicit '+', so IDs and order numbers are not recipients.
    assert CommunicationAgent.extract_phone("order 12345678 shipped") is None


# ── Command parsing ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "command,target,text",
    [
        ("message +919876543210 saying hello there", "+919876543210", "hello there"),
        ("send whatsapp to bhumi saying hello", "bhumi", "hello"),
        ("open whatsapp and message bhumi hi", "bhumi", "hi"),
        ("whatsapp message bhumi saying hi", "bhumi", "hi"),
        ("message bhumi hi", "bhumi", "hi"),
        ("text +919876543210 hello", "+919876543210", "hello"),
        ("open whatsapp", "", ""),
    ],
)
def test_parse_whatsapp_command(planner, command, target, text):
    got_target, got_text = planner._parse_whatsapp_command(command)
    assert got_target == target
    assert got_text == text


def test_message_text_is_not_swallowed_into_the_contact(planner):
    """'message bhumi hi' once captured 'bhumi hi' as the whole contact name."""
    target, text = planner._parse_whatsapp_command("open whatsapp and message bhumi hi")
    assert target == "bhumi"
    assert text == "hi"


# ── The wrong-recipient bug ──────────────────────────────────────────────────
@pytest.mark.parametrize(
    "command,target,text",
    [
        ('open whatsapp and send message "Hello" to +917988280245', "+917988280245", "Hello"),
        ('send message "Hi there" to bhumi', "bhumi", "Hi there"),
        ('whatsapp "Good morning" to +917988280245', "+917988280245", "Good morning"),
    ],
)
def test_trailing_recipient_is_read_correctly(planner, command, target, text):
    """
    English puts the recipient last as often as first. Reading only the leading
    form made the literal word "message" the recipient, and the real number was
    left inside the message body.
    """
    got_target, got_text = planner._parse_whatsapp_command(command)
    assert got_target == target
    assert got_text == text


@pytest.mark.parametrize("filler", ["message", "msg", "send", "whatsapp", "text", "to"])
def test_filler_words_are_never_treated_as_a_recipient(planner, filler):
    assert planner._clean_wa_target(filler) == ""
    assert planner._resolve_phone_number(filler)["phone"] is None


@pytest.fixture
def no_saved_contacts(planner, monkeypatch):
    """Takes the typed `contacts` table out of the picture.

    The tests below are about the **legacy** similarity-search path and its four
    guards, which now run only when the contacts table has no answer. Without
    this they assert a negative about a store any other test can write to — and
    that is exactly how they broke: `test_conversation_memory.py` saves a
    contact called "Bhumi" to demonstrate case-insensitive lookup, the table is
    session-scoped, and suddenly "bhumi" resolved here.

    Stubbing the newer path is more honest than renaming the fixture data,
    because it says what these tests are actually about.
    """
    monkeypatch.setattr(planner.memory_agent, "get_contact", lambda name: None)


def test_conversation_transcripts_cannot_supply_a_recipient(
    planner, monkeypatch, no_saved_contacts
):
    """
    recall() is a TF-IDF similarity search and returns loosely related rows,
    including saved conversation turns. Lifting a number out of one is exactly
    how a message was addressed to a stranger.
    """
    monkeypatch.setattr(
        planner.memory_agent, "recall",
        lambda q, limit=8: {"matches": [
            {"key": "turn_20260808_001132", "value": "user said message +919876543210 saying hi"},
            {"key": "my favourite editor", "value": "VSCode, call +919876543210 for support"},
        ]},
    )
    assert planner._resolve_phone_number("bhumi")["phone"] is None


def test_only_contact_shaped_memories_resolve(planner, monkeypatch, no_saved_contacts):
    """The key must name the person AND read like a contact record."""
    monkeypatch.setattr(
        planner.memory_agent, "recall",
        lambda q, limit=8: {"matches": [
            # Mentions bhumi, but is not a contact record.
            {"key": "bhumi's favourite food", "value": "pasta, table +919876543210"},
        ]},
    )
    assert planner._resolve_phone_number("bhumi")["phone"] is None


def test_end_to_end_uses_the_number_the_user_typed(planner, stub_whatsapp):
    """The reported bug, end to end: the number typed is the number used.

    `normalise_phone` once stripped every non-digit from arbitrary text and
    `recall` is a similarity search, so between them a message was once
    addressed to a number lifted from an unrelated saved transcript. The chat
    that opens must be the one the user named.
    """
    res = _exec(planner.process_command(
        'open whatsapp and send message "Hello" to +917988280245'
    ))
    assert res.get("success") is True
    assert stub_whatsapp["opened"] == [("917988280245", "Hello")]
    assert stub_whatsapp["sent"] == []


# ── Teaching a number ────────────────────────────────────────────────────────
@pytest.fixture
def no_memory_writes(planner, monkeypatch):
    """
    Capture saved contacts instead of writing them. memories.db is the user's
    real assistant memory; a suite must not leave relatives in it.
    """
    saved = {}
    monkeypatch.setattr(
        planner.memory_agent, "remember",
        lambda key, value, topic="general": saved.update({key: value}) or {"success": True},
    )
    monkeypatch.setattr(
        planner.memory_agent, "recall",
        lambda query, limit=8, *, contextual=False: {"matches": [
            {"key": k, "value": v} for k, v in saved.items()
            if query.strip().lower() in k.lower()
        ]},
    )

    # The typed `contacts` table has to be intercepted too, and forgetting it is
    # what this comment is here to prevent. Stubbing only `remember`/`recall`
    # left `save_contact` writing to the real table, which is session-scoped —
    # so "papa" taught by one test was still known in the next, and the test
    # that asserts an *unknown* contact prompts for a number found one already
    # saved. Isolation has to cover every store a command can reach.
    contacts = {}

    def _save_contact(name, phone="", email="", source="user"):
        row = contacts.setdefault(name.strip().lower(), {"name": name, "phone": "", "email": ""})
        if phone:
            row["phone"] = phone
        if email:
            row["email"] = email
        return {"success": True}

    monkeypatch.setattr(planner.memory_agent, "save_contact", _save_contact)
    monkeypatch.setattr(
        planner.memory_agent, "get_contact",
        lambda name: contacts.get((name or "").strip().lower()),
    )
    return saved


@pytest.mark.parametrize(
    "command,key,value",
    [
        ("papa number is +919996624322", "papa's number", "+919996624322"),
        ("mummy's number is 9876543210", "mummy's number", "+919876543210"),
        ("remember bhaiya number is 09812345678", "bhaiya's number", "+919812345678"),
        ("save didi contact number 9812345678", "didi's number", "+919812345678"),
    ],
)
def test_natural_phrasings_save_a_contact_number(planner, no_memory_writes, command, key, value):
    """
    Every one of these previously fell through to chitchat and was answered with
    a greeting, so a number could only be taught via one exact phrasing.
    """
    res = _exec(planner.process_command(command))
    assert res.get("success") is True
    assert no_memory_writes.get(key) == value


def test_number_with_no_owner_asks_whose_it_is(planner, no_memory_writes):
    """'the number is +91…' must not be filed under "the's number"."""
    res = _exec(planner.process_command("the number is +919996624322"))
    assert res.get("success") is False
    assert res.get("error") == "NO_CONTACT_NAME"
    # Conversation turns are stored via the same remember() call, so assert on
    # contact records specifically rather than on the store being untouched.
    contacts = {k: v for k, v in no_memory_writes.items() if k.endswith("'s number")}
    assert contacts == {}


# ── The follow-up flow ───────────────────────────────────────────────────────
def test_unknown_contact_asks_then_saves_then_resumes(planner, stub_whatsapp, no_memory_writes):
    """The screenshot flow: ask for the number, then carry on with the message."""
    first = _exec(planner.process_command("papa on WhatsApp hello"))
    assert first.get("awaiting_contact_number") is True
    assert stub_whatsapp["opened"] == []

    second = _exec(planner.process_command("9996624322"))
    assert no_memory_writes.get("papa's number") == "+919996624322"
    # The original message is carried through and typed, not discarded — the
    # point of parking it was never to make the user retype the whole command.
    assert second.get("awaiting_tier2_approval") is not True
    assert stub_whatsapp["opened"] == [("919996624322", "hello")]
    assert stub_whatsapp["sent"] == []


def test_mid_sentence_on_whatsapp_is_not_message_text(planner):
    """'papa on WhatsApp hello' put "on WhatsApp hello" in the body."""
    target, text = planner._parse_whatsapp_command("papa on WhatsApp hello")
    assert target == "papa"
    assert text == "hello"


def test_known_contact_routes_bare_message_to_whatsapp(planner, stub_whatsapp, no_memory_writes):
    """'message papa saying hi' fell through to chitchat once papa was known."""
    planner.process_command("papa number is 9996624322")
    planner.pending_clarification = None
    res = _exec(planner.process_command("message papa saying good morning"))
    assert res.get("success") is True
    assert stub_whatsapp["opened"] == [("919996624322", "good morning")]


def test_unknown_bare_name_does_not_become_a_whatsapp_message(planner, stub_whatsapp, no_memory_writes):
    """Without a saved number the command must not be hijacked from email."""
    _exec(planner.process_command("message someone_unknown_xyz saying hi"))
    assert stub_whatsapp["opened"] == []


def test_malformed_number_target_says_so(planner, stub_whatsapp):
    """'WhatsApp 79828 0245 hello' opened a chat with +798280245."""
    res = _exec(planner.process_command("WhatsApp 79828 0245 hello"))
    assert res.get("error") == "BAD_PHONE"
    assert "9 digits" in res["message"]
    assert stub_whatsapp["opened"] == []


# ── Number resolution ────────────────────────────────────────────────────────
def test_direct_number_needs_no_lookup(planner):
    assert planner._resolve_phone_number("+919876543210")["phone"] == "919876543210"


def test_unknown_name_reports_how_to_fix_it(planner):
    res = planner._resolve_phone_number("nobody_known_xyz")
    assert res["phone"] is None
    assert "remember" in res["message"].lower()


def test_remembered_number_is_found(planner, monkeypatch):
    """
    Stubs recall rather than calling `remember`: memories.db is the user's real
    assistant memory, and a test suite should not leave fake contacts in it.
    """
    monkeypatch.setattr(
        planner.memory_agent, "recall",
        lambda query, limit=5: {
            "matches": [{"key": "testcontact's number", "value": "+919812345678"}]
        },
    )
    resolved = planner._resolve_phone_number("testcontact")
    assert resolved["phone"] == "919812345678"
    assert "remembered" in resolved["source"]


# ── Preparing, never sending ─────────────────────────────────────────────────
def test_a_message_is_typed_and_not_sent(planner, stub_whatsapp):
    """The chat opens with the text prepared; MONDAY does not send."""
    res = _exec(planner.process_command("message +919876543210 saying hello"))
    assert res.get("success") is True
    assert res.get("awaiting_tier2_approval") is not True, "nothing to approve"
    assert stub_whatsapp["opened"] == [("919876543210", "hello")]
    assert stub_whatsapp["sent"] == []


def test_opening_with_no_message_opens_an_empty_chat(planner, stub_whatsapp):
    res = _exec(planner.process_command("whatsapp +919876543210"))
    assert res.get("success") is True
    assert res.get("awaiting_tier2_approval") is not True
    assert stub_whatsapp["opened"] == [("919876543210", "")]
    assert stub_whatsapp["sent"] == []


def test_send_command_opens_prepared_chat_without_sending(planner, stub_whatsapp):
    res = _exec(planner.process_command("send whatsapp to +919876543210 saying hello"))
    assert res["success"] is True
    assert res["message_sent"] is False
    assert stub_whatsapp["opened"] == [("919876543210", "hello")]
    assert stub_whatsapp["sent"] == []


def test_unknown_number_still_asks_whose_it_is(planner, stub_whatsapp):
    res = _exec(planner.process_command("send whatsapp to nobody_known_xyz saying hi"))
    assert res.get("awaiting_tier2_approval") is not True
    assert stub_whatsapp["opened"] == []
    assert stub_whatsapp["sent"] == []


# ── Honesty of the reported outcome ──────────────────────────────────────────
def test_explicit_desktop_send_keeps_body_and_consumes_confirmation_once(planner, stub_whatsapp):
    body = "I am prepared now to go to Sam, please!"
    request = "send WhatsApp now to +919876543210 saying " + body
    pending = _exec(planner.process_command(request))
    assert pending.get("awaiting_tier2_approval"), pending
    assert stub_whatsapp["opened"] == [("+919876543210", body)]
    assert not stub_whatsapp["sent"]
    for _ in range(2):
        planner.process_command("yes", approval_id=pending["approval_id"], request_id="wa-once")
    assert stub_whatsapp["sent"] == [{"phone": "+919876543210", "text": body}]


def test_send_whatsapp_is_an_implemented_tier2_action():
    assert "send_whatsapp" in TIER_2_ACTIONS
    assert "send_whatsapp" in TIER_2_IMPLEMENTED
    assert classify_action_risk("send_whatsapp")[0] == 2


def test_desktop_link_falls_back_to_whatsapp_web(monkeypatch):
    opened = []

    def unavailable(_url):
        raise OSError("WhatsApp desktop is not installed")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("agents.comms_agent.os.startfile", unavailable, raising=False)
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    monkeypatch.setattr("agents.comms_agent.log_action", lambda *_args, **_kwargs: None)

    result = CommunicationAgent().open_whatsapp_chat("+919876543210", "hello there")

    assert result["success"] is True
    assert result["opened_in"] == "WhatsApp Web"
    assert result["message_sent"] is False
    assert opened == [
        "https://web.whatsapp.com/send?phone=919876543210&text=hello+there"
    ]


@pytest.mark.parametrize("case", ["ok", "number", "draft", "unknown"])
def test_desktop_adapter_verifies_chat_and_never_retries(case, monkeypatch):
    from types import SimpleNamespace
    from core.pilot.whatsapp import submit

    invoked = []
    monkeypatch.setattr("core.pilot.whatsapp.time.sleep", lambda _: None)

    def control(role, name):
        return SimpleNamespace(Name=name, ControlTypeName=role+"Control", IsOffscreen=False,
                               IsPassword=False, IsEnabled=True, AutomationId="",
                               GetChildren=lambda: [], GetRuntimeId=lambda: role)

    root = control("Window", "")
    header = control("Header", "+1 555 0102" if case == "number" else "+1 555 0101")
    field = control("Edit", "Type a message")
    field.Value = "hello"
    field.GetValuePattern = lambda: field
    button = control("Button", "Send")

    def invoke(**kwargs):
        invoked.append(True)
        if case == "unknown":
            raise OSError()
        field.Value = ""

    button.GetInvokePattern = lambda: SimpleNamespace(Invoke=invoke)
    root.GetChildren = lambda: [header, field, button]

    def visible():
        if case == "draft":
            field.Value = "changed"
        return "hello" if invoked else ""

    desktop = SimpleNamespace(win=root, window=(1, "whatsapp.exe"), guard=lambda: None, visible_text=visible)
    if case in {"draft", "number"}:
        with pytest.raises(ValueError):
            submit(desktop, "15550101", "hello")
        assert not invoked
    else:
        assert submit(desktop, "15550101", "hello") == (case == "ok")
        assert invoked == [True]
