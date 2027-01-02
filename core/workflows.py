"""Bounded local workflows. Only observed file paths and validated addresses flow into drafts."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from uuid import uuid4

from core.contracts import AgentResult, FileRead, SystemQuery
from core.desktop_paths import desktop_path
from core.providers import cancelled
from core.sessions import envelope, stopped

_EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")
_FILES = re.compile(r"\b(?:latest|most recent|newest|last modified)\b.*\b(?:pdfs?|reports?|documents?)\b", re.I)
_ORDINALS = {"first": 0, "second": 1, "third": 2, "last": -1}


@dataclass(frozen=True)
class Document:
    path: Path
    modified: int
    size: int

    @classmethod
    def observe(cls, path):
        stat = path.stat()
        return cls(path, stat.st_mtime_ns, stat.st_size)

    def valid(self):
        try:
            return self.path.is_file() and self == self.observe(self.path)
        except OSError:
            return False


def folders():
    return {"downloads": Path.home() / "Downloads", "documents": Path.home() / "Documents",
            "desktop": desktop_path()}


def fail(message, error="WORKFLOW_FAILED"):
    return AgentResult.failed(message, error=error).as_dict()


def battery_advice(planner, command):
    result = planner.computer_agent.get_battery_status()
    if not result.get("success") or not result.get("has_battery"):
        return result
    percent, ac = result.get("percentage"), result.get("power_plugged")
    if ac:
        advice = "You're already connected to power."
    elif ac is None or percent is None:
        advice = "I can't verify the current power state."
    elif percent < 30:
        advice = "I'd plug in now."
    else:
        advice = "Keep the charger handy for longer use."
    seconds = result.get("seconds_left")
    if not ac and seconds and seconds > 0:
        advice += f" Windows estimates about {round(seconds / 60)} minutes left at the current load."
    elif not ac:
        advice += " Charge percentage alone doesn't tell me how long it will last."
    result["message"] += " " + advice
    result["skill"] = "battery_status"
    return result


def _addresses(planner, name):
    if _EMAIL.fullmatch(name):
        return [dict(name=name, email=name)]
    return [c for c in planner.memory_agent.list_contacts() if _EMAIL.fullmatch(c.get("email") or "")
            and name.casefold() in c["name"].casefold()]


def _choose(planner, data, who, approved=False):
    contacts = _addresses(planner, who)
    data["contacts"] = contacts
    if len(contacts) == 1:
        return _draft(planner, data, contacts[0], approved=approved)
    message = "Which recipient? Reply with a number or an email address." if contacts else (
        f"I need an email address for {who}. Nothing has been sent.")
    message += "".join(f"\n{i}. {c['name']} <{c['email']}>" for i, c in enumerate(contacts, 1))
    planner.pending_clarification = dict(step="workflow_contact", data=data)
    return dict(success=True, pending_clarification=True, message=message, state="waiting",
                trace=data["trace"])


def _draft(planner, data, recipient, approved=False):
    if not approved:
        return planner._request_write_permission(
            data.get("command", "draft an email"),
            "save a local email draft",
            executor="workflow_draft",
            payload={"data": data, "recipient": recipient},
        )
    if cancelled():
        return fail("Stopped before drafting.", "CANCELLED")
    if not all(d.valid() for d in data["docs"]):
        return fail("A source changed. Please run the search again.", "STALE_SOURCE")
    subject = "Summary of " + data["docs"][0].path.name
    body = data.get("body") or f"Hi {recipient['name']},\n\nHere are the key points.\n\n{data['summary']}"
    result = planner.comms_agent.draft_email(recipient["email"], subject, body)
    if not result.get("success"):
        return result
    destination = "Gmail" if result.get("draft_location") == "gmail" else "local staging"
    planner.conversation.draft = dict(data, recipient=recipient, body=body,
                                      subject=subject, draft_id=result["draft_id"])
    result.update(message=f"Draft saved to {destination} for {recipient['email']}\n"
                          f"Subject: {subject}\n\n{body}\n\n"
                          "Nothing sent. Say 'send the draft' to review delivery.",
                  body=body, subject=subject, to=recipient["email"], state="drafted",
                  speech="The draft is ready for review. Nothing was sent.",
                  trace=data["trace"] + [{"step": "draft", "id": result["draft_id"]}])
    return result


def resume(planner, pending, reply, emit):
    data = pending["data"]
    if reply.lower() in {"cancel", "stop", "no", "never mind"}:
        return stopped(reply)
    if pending["step"] == "workflow_folder":
        if reply.lower() not in folders():
            planner.pending_clarification = pending
            return envelope(reply, dict(success=False, pending_clarification=True,
                                        message="Choose Downloads, Documents or Desktop, or cancel."))
        result = _documents(planner, data["command"], reply.lower(), emit)
    else:
        contacts = data["contacts"]
        index = int(reply) - 1 if reply.isdigit() and len(reply) <= 3 else -1
        if 0 <= index < len(contacts):
            result = _draft(planner, data, contacts[index])
        elif _EMAIL.fullmatch(reply):
            result = _draft(planner, data, dict(name=reply, email=reply))
        else:
            matches = [c for c in contacts if reply.lower() in c["name"].lower()]
            if len(matches) == 1:
                result = _draft(planner, data, matches[0])
            else:
                planner.pending_clarification = pending
                result = dict(success=False, pending_clarification=True,
                              message="Choose one listed contact, give an email address or cancel.")
    return envelope(reply, result, "workflow")


def _documents(planner, command, scope, emit, approved=False):
    if not scope:
        planner.pending_clarification = dict(step="workflow_folder", data={"command": command})
        return dict(success=True, pending_clarification=True, state="waiting",
                    message="Which folder should I check — Downloads, Documents or Desktop?")
    compare = bool(re.search(r"\bcompare\b", command, re.I))
    root = folders()[scope].resolve()
    suffixes = {".pdf"} if "pdf" in command.lower() else {".pdf", ".txt", ".md"}
    emit("progress", {"step": "Finding recent documents"})
    try:
        docs = [Document.observe(p) for p in root.iterdir() if p.suffix.lower() in suffixes
                and p.is_file() and not p.is_symlink() and p.resolve().parent == root]
        docs.sort(key=lambda d: d.modified, reverse=True)
    except OSError:
        return fail(f"I can't read {root}. Check the folder and its permissions.")
    count = 2 if compare else 1
    if len(docs) < count:
        return fail(f"I need {count} matching document(s) in {root}.", "NO_DOCUMENTS")
    if len(docs) > count and docs[count].modified == docs[count-1].modified:
        return fail("Several files have the same timestamp. Name the documents to use.", "AMBIGUOUS_FILE")
    docs = docs[:count]
    planner.conversation.references = [str(d.path) for d in docs]
    trace, parts = [], []
    for d in docs:
        if cancelled() or not d.valid():
            return fail("Stopped before reading the document.", "INTERRUPTED")
        emit("progress", {"step": f"Reading {d.path.name}"})
        item = planner.document_agent.summarize_document(str(d.path), max_sentences=3)
        if not item.get("success") or not item.get("summary") or not d.valid():
            return fail(f"I could not verify a summary for {d.path.name}.")
        trace.append({"step": "summarize", "file": str(d.path), "evidence": item.get("evidence")})
        parts.append(f"{d.path.name}\n{item['summary']}")
    text = "\n\n".join(parts)
    if compare:
        terms = [set(re.findall(r"[a-z]{4,}", part.lower())) for part in parts]
        common = ", ".join(sorted(terms[0] & terms[1])[:12])
        text += "\n\nShared terms in the excerpts: " + (common or "none")
        for d, own, other in zip(docs, terms, reversed(terms)):
            text += f"\nOnly in the {d.path.name} excerpt: " + (", ".join(sorted(own - other)[:10]) or "none")
    match = re.search(r"\bdraft (?:an? )?(?:e-?mail|message) (?:to|for) (.+?)[.!?]*$", command, re.I)
    if match:
        return _choose(
            planner, dict(docs=docs, summary=text, trace=trace, command=command),
            match[1].strip(), approved=approved,
        )
    if re.search(r"\b(?:save|make|create) (?:it |this |the comparison )?(?:as )?a note\b", command, re.I):
        if cancelled():
            return fail("Stopped before saving.", "CANCELLED")
        key = "comparison_" + uuid4().hex[:10]
        if not approved:
            return planner._request_write_permission(
                command,
                "save this summary as a note",
                executor="workflow_note",
                payload={"key": key, "text": text, "trace": trace},
            )
        note = planner.memory_agent.remember(key, text, topic="user_notes")
        note["trace"] = trace
        return note
    return AgentResult.ok(text, evidence=FileRead(path=str(docs[0].path), bytes_read=docs[0].size),
                          data={"trace": trace, "paths": planner.conversation.references}).as_dict()


def dispatch(planner, command, emit, *, approved=False):
    text = command.lower().strip()
    state = planner.conversation
    from core.pilot import assistant_tools
    assistant_result = assistant_tools.dispatch(planner, command, approved=approved)
    if assistant_result is not None:
        return assistant_result
    from core.dialogue import ordinal_answer
    ordinal = ordinal_answer(command, list(planner.recent_turns))
    if ordinal:
        return AgentResult.ok(ordinal, evidence=SystemQuery(source="conversation", detail="ordered list")).as_dict()
    if text.startswith("/web ") or re.match(r"^(?:what|which|who|when|where|how|tell me|explain).*\b(?:latest release|latest version|current version|release notes|with sources|with citations)\b", text):
        from core.retrieval import research
        query = command[5:].strip() if text.startswith("/web ") else command
        if re.search(r"\b(?:latest release|latest version)[?.!]*$", text):
            if not state.active_topic:
                return fail("Which product or project should I check?", "NEEDS_TOPIC")
            query += " " + state.active_topic
        return research(planner.browser_agent, query, emit)
    if re.match(r"^(?:(?:can you|please) )?(?:check|read|how|is|will|do i|what)", text) and (
            "battery" in text and re.search(r"\b(plug|last|advice|charge it|enough|charger)\b", text)):
        return battery_advice(planner, command)
    if _FILES.search(text) and re.match(r"^(?:please )?(?:find|compare|summari[sz]e|locate|get)\b", text):
        if re.search(r"\b(?:send|delete|remove|move)\b", text):
            return fail("I can summarize or draft first. Request any other action separately.")
        if re.search(r"\b(?:in|from|on) (?!my (?:downloads|desktop|documents)\b|downloads\b|desktop\b|documents\b)", text):
            return fail("Choose a folder I can search: Downloads, Desktop or Documents.", "UNKNOWN_FOLDER")
        scope = next((s for s in folders() if re.search(r"\b(?:in|from|on) (?:my )?" + s + r"\b", text)), "")
        return _documents(planner, command, scope, emit, approved=approved)
    follow = re.fullmatch(r"(?:please )?(?:summari[sz]e|read) (?:the )?(first|second|third|last)(?: one| file| result)?[.!]?", text)
    if follow:
        try:
            target = state.references[_ORDINALS[follow[1]]]
        except IndexError:
            return fail("Which file should I summarize? Give me its path.")
        if not Path(target).is_file():
            return fail("That file is no longer available.")
        return planner.document_agent.summarize_document(target)
    draft = state.draft
    if not draft:
        return None
    if text in {"send the draft", "send it", "send this draft", "send the email"}:
        if not all(d.valid() for d in draft["docs"]):
            return fail("The source changed. Recreate the draft before sending.")
        to = draft["recipient"]["email"]
        planner.pending_clarification = dict(step="confirm_send", type="email_send_confirm",
                                             to_email=to, subject=draft["subject"], body=draft["body"],
                                             draft_id=draft["draft_id"], original_command=command,
                                             workflow=True)
        return dict(success=True, pending_clarification=True, awaiting_send_confirmation=True,
                    message=f"Send this draft to {to}?\n{draft['subject']}\n\n{draft['body']}\n\nReply send or cancel.")
    if re.match(r"^(?:use the other|make (?:it|the draft) (?:more |friendlier|formal|professional)|change (?:the )?recipient)", text):
        changed = dict(draft)
        recipient = draft["recipient"]
        if "other" in text:
            choices = [c for c in draft["contacts"] if c["email"] != recipient["email"]]
            if len(choices) != 1:
                return fail("Specify which recipient to use.")
            recipient = choices[0]
        if "recipient" in text:
            changed.pop("body", None)
            return _choose(
                planner, changed, re.split(r"\bto\s+", command, flags=re.I)[-1],
                approved=approved,
            )
        friendly = "friend" in text
        greeting = "Hi" if friendly else "Dear"
        closing = "Thanks!" if friendly else "Kind regards"
        changed["body"] = f"{greeting} {recipient['name']},\n\nHere is the summary for your review.\n\n{draft['summary']}\n\n{closing}"
        return _draft(planner, changed, recipient, approved=approved)
    return None


def resume_approved_write(planner, pending):
    """Resume a pending workflow write using the payload captured before approval."""
    payload = pending.get("payload", {})
    if pending.get("executor") == "workflow_draft":
        return _draft(
            planner, payload["data"], payload["recipient"], approved=True
        )
    if pending.get("executor") == "workflow_note":
        note = planner.memory_agent.remember(
            payload["key"], payload["text"], topic="user_notes"
        )
        note["trace"] = payload["trace"]
        return note
    return fail("I can't safely resume that workflow write.", "UNKNOWN_WRITE_EXECUTOR")
