"""
Conversation-flow regressions found by driving the running app.

All three came from one screenshot of a real session:

  > send mail to sambhav.sehgal.007@gmail.com
    Draft ready. Subject: (no subject)  Body:        <- offered to send an empty email
  > subject : hello body: hii
    I didn't catch that. Reply 'send' or 'cancel'.   <- no way to supply the missing parts
  > open whatsapp and message bhumi hi
    ✓ Opened WhatsApp for contact 'bhumi hi'.        <- never messaged anyone; mis-parsed too
"""

from __future__ import annotations

import pytest

from core.planner import MasterPlanner


@pytest.fixture(scope="module")
def planner():
    p = MasterPlanner()
    p.enable_voice = False
    return p


@pytest.fixture(autouse=True)
def _clear_state(planner):
    planner.pending_clarification = None
    yield
    planner.pending_clarification = None


def _exec(res):
    return res["execution_result"]


# ── A bare recipient must not produce a sendable empty email ─────────────────
def test_bare_recipient_asks_for_subject_not_send_confirmation(planner):
    res = _exec(planner.process_command("send mail to a@b.com"))
    assert res.get("awaiting_subject") is True
    # Crucially NOT offering to send an empty message.
    assert res.get("awaiting_send_confirmation") is not True
    assert "(no subject)" not in res["message"]


def test_wizard_collects_subject_then_body_then_confirms(planner):
    planner.process_command("send mail to a@b.com")
    subj = _exec(planner.process_command("Quarterly update"))
    assert "body" in subj["message"].lower()

    body = _exec(planner.process_command("Numbers attached."))
    assert body.get("awaiting_send_confirmation") is True
    assert "Quarterly update" in body["message"]
    assert "Numbers attached." in body["message"]
    assert body.get("delivered") is not True


def test_fully_specified_command_still_goes_straight_to_confirmation(planner):
    """The one-liner path must not be made slower by the wizard."""
    res = _exec(
        planner.process_command('send mail to a@b.com subject "Hi" body "Hello"')
    )
    assert res.get("awaiting_send_confirmation") is True
    assert res.get("awaiting_subject") is not True


@pytest.mark.parametrize(
    ("command", "heard_recipient"),
    [
        (
            "Open Gmail and write an e-mail draft to www.sumber-0-0-7-wardrobe-gmail.com",
            "www.sumber-0-0-7-wardrobe-gmail.com",
        ),
        (
            "open Chrome and write an email to some of 007 at theregival.com",
            "some of 007 at theregival.com",
        ),
    ],
)
def test_open_browser_and_write_email_starts_composer(
    planner, monkeypatch, command, heard_recipient
):
    monkeypatch.setattr("agents.comms_agent.search_local_contacts", lambda _name: [])
    result = _exec(planner.process_command(command))

    assert result.get("contact_unresolved") is True
    assert "email address" in result["message"].lower()
    assert heard_recipient in result["message"]


def test_write_email_pattern_is_not_stolen_by_direct_answer_mode(planner):
    decision = planner.router.route("write email to a@b.com")

    assert decision.stage == "pattern"
    assert decision.skill.name == "compose_email"


def test_email_wizard_opens_prefilled_gmail_without_api_credentials(planner, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setattr(planner.conversation, "private", False)
    monkeypatch.setenv("MONDAY_GMAIL_DRAFTS", "off")
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(
        "agents.comms_agent.create_google_gmail_draft",
        lambda *_args: pytest.fail("browser composition must not call the Gmail API"),
    )

    start = _exec(planner.process_command("write email to a@b.com"))
    assert start["pending_clarification"]
    planner.process_command("Quarterly update")
    assert planner.pending_clarification["browser_compose"] is True
    result = _exec(planner.process_command("Numbers attached."))

    assert result["success"]
    assert result["draft_location"] == "browser"
    assert result.get("awaiting_send_confirmation") is not True
    assert "Nothing was sent" in result["message"]
    assert "Sign in if prompted" in result["message"]
    assert len(opened) == 1
    params = parse_qs(urlsplit(opened[0]).query)
    assert params["to"] == ["a@b.com"]
    assert params["su"] == ["Quarterly update"]
    assert params["body"] == ["Numbers attached."]


# ── The draft must be correctable at the confirmation prompt ────────────────
def test_subject_and_body_at_confirm_prompt_update_the_draft(planner):
    planner.process_command('send mail to a@b.com subject "old" body "old body"')
    res = _exec(planner.process_command("subject : hello body: hii"))

    assert res.get("updated") is True
    assert res["subject"] == "hello"
    assert res["body"] == "hii"
    # Still gated — an edit is not an approval.
    assert res.get("awaiting_send_confirmation") is True
    assert res.get("delivered") is not True


def test_edit_then_cancel_still_works(planner):
    planner.process_command('send mail to a@b.com subject "old" body "old body"')
    planner.process_command("subject: new body: text")
    res = _exec(planner.process_command("cancel"))
    assert res.get("cancelled") is True
    assert planner.pending_clarification is None


def test_genuinely_unclear_reply_still_reasks(planner):
    planner.process_command('send mail to a@b.com subject "s" body "b"')
    res = _exec(planner.process_command("purple monkey dishwasher"))
    assert res.get("awaiting_send_confirmation") is True
    assert res.get("updated") is not True
    assert planner.pending_clarification is not None


# ── WhatsApp ────────────────────────────────────────────────────────────────
# The third screenshot bug was fixed by making the handler report honestly and
# prepare a chat without claiming to send. Its coverage now lives in
# tests/test_whatsapp.py, which tests parsing, number resolution, and app/Web
# preparation against stubbed agent calls.
#
# The one assertion kept here is the original regression, because it is the bug
# the screenshot showed: the message text must not be swallowed into the contact
# name. "message bhumi hi" once produced contact "bhumi hi".


def test_message_text_is_not_swallowed_into_contact_name(planner):
    target, text = planner._parse_whatsapp_command("open whatsapp and message bhumi hi")
    assert target == "bhumi"
    assert text == "hi"
