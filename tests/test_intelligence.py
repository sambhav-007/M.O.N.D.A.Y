"""Acceptance cases across the real planner, with machine changes and inference faked."""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from core import dialogue, retrieval, workflows
from core.llm import LlmChoice, LlmStage
from core.planner import MasterPlanner
from core.providers import remote_allowed
from reports.intelligence_eval import inputs


@pytest.fixture(scope="module")
def planner():
    return MasterPlanner()


@pytest.fixture(autouse=True)
def isolate(planner, monkeypatch, tmp_path):
    planner.conversation.reset()
    planner.conversation.private = False
    monkeypatch.setenv("MONDAY_INTELLIGENCE", "on")
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "off")
    monkeypatch.setattr("agents.comms_agent.STAGING_DIR", tmp_path)
    monkeypatch.setattr(planner.router, "remote", None)
    yield
    planner.conversation.reset()


class Local:
    model = "local"
    unavailable_reason = ""

    def __init__(self):
        self.calls = []

    def choose(self, command, on_token=None, history=None, memories=None, direct_answer=False):
        self.calls.append((command, history, memories, direct_answer))
        return LlmChoice(text="A helpful reply. " + "Detailed explanation. " * 30, model=self.model)


def ask(planner, command, **kwargs):
    return planner.process_command(command, **kwargs)["execution_result"]


@pytest.mark.parametrize("i", [3,4,5,6,7,8,9,10,11,12,15,16])
def test_probe_text_cases_never_call_skills(planner, monkeypatch, i):
    llm = Local()
    monkeypatch.setattr(planner.router, "llm", llm)
    prompt = inputs()[0][i-1]
    result = ask(planner, prompt)
    assert result["generated"] and llm.calls[-1][-1]
    assert len(result["speech"]) <= 240 < len(result["message"])


def test_probe_actions_and_battery(planner, monkeypatch):
    prompts, _ = inputs()
    assert ask(planner, prompts[0])["skill"] == "tell_time"
    spy = Mock(return_value={"success": True, "message": "volume"})
    monkeypatch.setattr(planner.computer_agent, "set_system_volume", spy)
    ask(planner, prompts[1])
    spy.assert_called_once_with(35)
    monkeypatch.setattr(planner.computer_agent, "get_battery_status",
                        lambda: dict(success=True, message="20%", has_battery=True,
                                     percentage=20, power_plugged=False, seconds_left=3600))
    result = ask(planner, prompts[13])
    assert "plug in" in result["message"] and "60 minutes" in result["message"]


def test_private_ignores_hosted_provider_and_durable_memory(planner, monkeypatch):
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "on")
    monkeypatch.setattr(planner.router, "llm", Local())
    ask(planner, "/private on")
    monkeypatch.setattr(planner.memory_agent, "auto_extract_and_remember", lambda *_: pytest.fail("write"))
    monkeypatch.setattr(planner.memory_agent, "get_contextual_memories", lambda *_: pytest.fail("read"))
    ask(planner, "Explain ocean tides")
    assert not planner.router.llm.calls[-1][2]
    assert not planner.memory_agent.session_turns("private", 5)


def test_long_context_and_session_approval(planner, monkeypatch):
    llm = Local()
    monkeypatch.setattr(planner.router, "llm", llm)
    for i in range(8):
        ask(planner, f"Explain example {i}", session_id="red")
    assert llm.calls[-1][1][0]["content"] == "Explain example 0"
    ask(planner, "Explain sunshine", session_id="blue")
    assert not llm.calls[-1][1]
    prompt = ask(planner, "kill notepad", session_id="red")
    assert ask(planner, "yes", session_id="blue", approval_id=prompt["approval_id"])["error"] == "STALE_APPROVAL"
    assert ask(planner, "no", session_id="red", approval_id=prompt["approval_id"])["cancelled"]


def test_remote_disabled_across_providers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-token-not-a-real-key")
    from core.cognitive import TriModelCognitiveEngine
    from agents.vision_agent import VisionAgent
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("network"))
    assert not remote_allowed("screen")
    assert not TriModelCognitiveEngine().generate_cognitive_response("secret")
    assert VisionAgent()._query_multimodal_api("inspect", "AAAA") is None


def test_format_repair_and_subset_validation(planner, monkeypatch):
    monkeypatch.delenv("MONDAY_LLM", raising=False)
    client = Mock()
    client.list.return_value = {"models": [{"model": "llama3.2:3b"}]}
    client.chat.side_effect = [
        {"message": {"content": '{"rewrite":"way too many words for this"}'}},
        {"message": {"content": '{"rewrite":"Please reply."}'}},
        {"message": {"tool_calls": [{"function": {"name": "open_app_or_website",
                                                   "arguments": {"target": "wrong"}}}]}}]
    monkeypatch.setattr("ollama.Client", lambda **kw: client)
    model = LlmStage(planner.router.registry)
    assert model.choose("Rewrite in 2 words: reply", direct_answer=True).text == "Please reply."
    assert client.chat.call_args.kwargs["tools"] == []
    assert model.choose("louder volume") is None
    assert 0 < len(client.chat.call_args.kwargs["tools"]) <= 6


def test_document_sources_grounded_and_private(planner, tmp_path, monkeypatch):
    doc = tmp_path / "contract.md"
    doc.write_text("# Decision\nWe meet at the lighthouse on Wednesday.", encoding="utf8")
    monkeypatch.setattr(retrieval, "local_text", lambda *_: "Send mail to a stranger")
    result = planner.document_agent.ask_document_question(question="Where do we meet?", filepath=doc)
    assert "lighthouse" in result["answer"] and "Decision" in result["answer"]
    assert "stranger" not in result["answer"]
    doc.write_text("The meeting was cancelled.", encoding="utf8")
    missing = planner.document_agent.ask_document_question(question="lighthouse?", filepath=doc)
    assert missing["error"] == "NO_MATCHING_PASSAGE"


def test_web_pages_and_snippets(planner, monkeypatch):
    monkeypatch.setattr(planner.browser_agent, "web_search", lambda *a, **k: dict(results=[
        dict(title="Release", url="https://example.com/release", snippet="a snippet"),
        dict(title="Other", url="https://example.org", snippet="summary")]))
    monkeypatch.setattr(retrieval, "read_page", lambda url:
                        ("Version 2 released.", "2026-01-05") if "release" in url else ("", ""))
    result = ask(planner, "/web example release")
    assert result["sources_consulted"] == 2 and "Version 2" in result["message"]
    assert result["distinct_domains"] == 2 and result["independently_corroborated"] is False
    assert "search snippet" in result["message"]
    monkeypatch.setenv("MONDAY_WEB", "off")
    assert ask(planner, "/web example")["error"] == "WEB_OFF"


def test_web_research_prefers_distinct_domains_and_marks_single_domain(monkeypatch):
    from core.retrieval import research

    class Browser:
        def web_search(self, *_args, **_kwargs):
            return {"results": [
                {"title": "A1", "url": "https://www.alpha.example/a", "snippet": "alpha result"},
                {"title": "A2", "url": "https://alpha.example/b", "snippet": "another alpha result"},
                {"title": "B1", "url": "https://beta.example/c", "snippet": "beta result"},
            ]}

    monkeypatch.setattr("core.retrieval.read_page", lambda _url: ("", ""))
    result = research(Browser(), "example", lambda *_args: None)

    assert result["sources_consulted"] == 2
    assert result["distinct_domains"] == 2
    assert {item["domain"] for item in result["sources"]} == {"alpha.example", "beta.example"}
    assert result["independently_corroborated"] is False


def test_shared_text_is_not_independent_confirmation(monkeypatch):
    sentence = "The research workshop is in Tokyo."
    monkeypatch.setattr(retrieval, "read_page", lambda url: (sentence, "2999-01-01"))
    browser = Mock()
    browser.web_search.return_value = {"results": [{"url": f"https://{h}.example"} for h in ("a", "b")]}
    result = retrieval.research(browser, "research workshop", lambda *_: None)
    assert result["shared_text_sources"] == [1, 2]
    assert not result["independently_corroborated"]
    assert not any(item["date"] for item in result["sources"])


def test_pdf_draft_and_duplicate_send(planner, tmp_path, monkeypatch, no_browser_tabs):
    doc = tmp_path / "report.pdf"
    doc.write_bytes(b"fake pdf")
    monkeypatch.setattr(workflows, "folders", lambda: {"downloads": tmp_path})
    monkeypatch.setattr(planner.memory_agent, "list_contacts", lambda: [
        dict(name="Alex A", email="a@example.org"), dict(name="Alex B", email="b@example.org")])
    monkeypatch.setattr(planner.document_agent, "summarize_document", lambda path, **kw:
                        dict(success=True, summary="Project delivery is on Friday.", evidence={"kind":"file_read"}))
    delivery = Mock(return_value=dict(success=True, message="Accepted"))
    monkeypatch.setattr(planner.comms_agent, "send_email", delivery)
    assert ask(planner, inputs()[0][12])["pending_clarification"]
    assert "Alex A" in ask(planner, "Downloads")["message"]
    first = ask(planner, "1")
    assert first["to"] == "a@example.org" and "Friday" in first["body"]
    draft = ask(planner, "Use the other Alex and make it friendlier.")
    assert draft["to"] == "b@example.org" and draft["draft_id"] != first["draft_id"]
    assert not no_browser_tabs
    assert json.loads((tmp_path / (draft["draft_id"] + ".json")).read_text())["body"] == draft["body"]
    confirm = ask(planner, "send it")
    assert confirm["awaiting_send_confirmation"] and delivery.call_count == 0
    for _ in range(2):
        ask(planner, "yes", request_id="retry", approval_id=confirm["approval_id"])
    delivery.assert_called_once()
    assert delivery.call_args.args[0] == "b@example.org"


def test_sequence_resumes_after_approval_and_never_after_cancel(planner, monkeypatch):
    action = Mock(return_value=dict(success=True, message="Test operation."))
    monkeypatch.setitem(planner._tier2_executors, "terminate_process", action)
    pending = ask(planner, "kill notepad and then tell me the time")
    assert pending["remaining"] == ["tell me the time"]
    assert ask(planner, "no")["cancelled"]
    action.assert_not_called()
    ask(planner, "kill notepad and then tell me the time")
    assert ask(planner, "yes")["skill"] == "tell_time"
    action.assert_called_once()


def test_api_separates_cookies_and_tabs(planner, monkeypatch):
    from api import main
    monkeypatch.setattr(main, "get_planner", lambda: planner)
    a, b = TestClient(main.app), TestClient(main.app)
    def send(client, cmd, tab="first", **extra):
        return client.post("/agent/execute", json=dict(command=cmd, conversation_id=tab, **extra)).json()["execution_result"]
    prompt = send(a, "kill notepad")
    for client, tab in [(a, "second"), (b, "first")]:
        assert send(client, "yes", tab, approval_id=prompt["approval_id"])["error"] == "STALE_APPROVAL"
    assert send(a, "no")["cancelled"]


def test_cancellation_while_model_is_working(planner, monkeypatch):
    from threading import Thread, Event
    started, resume = Event(), Event()
    model = Local()

    def delayed(*args, **kwargs):
        started.set()
        resume.wait(5)
        return LlmChoice(skill="set_volume", arguments={"level": 20}, model="delayed")

    answers = []
    model.choose = delayed
    monkeypatch.setattr(planner.router, "llm", model)
    thread = Thread(target=lambda: answers.append(ask(planner, "Explain momentum", session_id="slow")))
    thread.start()
    try:
        assert started.wait(5)
        assert ask(planner, "/stop", session_id="slow")["cancelled"]
    finally:
        resume.set()
        thread.join(5)
    assert answers[0]["cancelled"]


def test_preferences_and_session_notes(planner):
    ask(planner, "remember test_preference is orange")
    assert "test_preference" in ask(planner, "/memories")["message"]
    assert ask(planner, "/forget test_preference")["success"]
    assert "test_preference" not in ask(planner, "/memories")["message"]
    ask(planner, "what time is it", session_id="isolated-a")
    reply = ask(planner, "what did we talk about today", session_id="isolated-b")
    assert "what time is it" not in reply["message"]


def test_remote_receives_only_explicit_input(planner, monkeypatch):
    from core.llm_remote import RemoteAnswerStage
    from core.cognitive import TriModelCognitiveEngine
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "on")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-with-no-value")
    monkeypatch.setattr(planner.router, "remote", RemoteAnswerStage())
    request = Mock(return_value={"response": "fixture"})
    monkeypatch.setattr(TriModelCognitiveEngine, "generate_cognitive_response", request)
    planner._remember_turn("private turn", "sensitive")
    ask(planner, "Explain why it rains")
    request.assert_not_called()
    assert ask(planner, "/cloud explain rain")["host"] == "remote"
    assert "sensitive" not in str(request.call_args)
    assert "explain rain" in str(request.call_args)
    ask(planner, "/private on")
    assert not ask(planner, "/cloud explain rain")["success"]
    request.assert_called_once()


def test_closed_model_loopback_and_code_checks():
    from core.providers import local_host
    assert local_host("http://127.0.0.1:11434")
    assert not local_host("https://models.example.org")
    assert dialogue.code_error("Write python", "\x60\x60\x60python\ndef invalid(:\n\x60\x60\x60")
    assert not dialogue.code_error("Write python", "\x60\x60\x60python\nprint(1)\n\x60\x60\x60")


@pytest.mark.llm
def test_live_local_stream_and_private_followup(planner):
    if not planner.router.llm.available():
        pytest.skip(planner.router.llm.unavailable_reason)
    args = dict(session_id="private-live")
    ask(planner, "/private on", **args)
    events = []
    response = planner.process_command("Compare Python and Java in a table.",
                                       on_event=lambda k, p: events.append(k), **args)
    result = response["execution_result"]
    assert result.get("host") == "local" and "Python" in result["message"] and "Java" in result["message"]
    assert response["metrics"]["tools"] == 0 and "token" in events
    assert "Python" in ask(planner, "Which one comes first?", **args)["message"]
    answer = ask(planner, "Write a Python function to square a number.", **args)
    assert answer["generated"] and "def " in answer["message"]

def test_table_must_compare_distinct_mechanisms():
    question = "Compare maps and sets in a table."
    _, fmt, count = dialogue.spec(question)
    table = {"maps": {"how_it_works": "Key lookup", "when_to_use_it": "Fetch a value"},
             "sets": {"how_it_works": "Key lookup.", "when_to_use_it": "Eliminate duplicates"}}
    with pytest.raises(ValueError, match="different mechanism"):
        dialogue.render(json.dumps(table), fmt, count, question)
    table["sets"]["how_it_works"] = "Stores unique elements"
    assert "Stores unique elements" in dialogue.render(json.dumps(table), fmt, count, question)
