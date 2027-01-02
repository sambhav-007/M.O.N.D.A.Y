"""200 repeatable, offline contract cases. Text routing here is distinct from prose quality."""
import os
from unittest.mock import Mock

import pytest

from core import workflows, retrieval
from core.llm import LlmChoice
from core.planner import MasterPlanner
from reports.intelligence_scenarios import ANSWERS, FOLLOWUPS, EVIDENCE, ACTIONS, PLANS, NEGATIVES


@pytest.fixture(scope="module")
def planner():
    return MasterPlanner()


@pytest.fixture(autouse=True)
def reset(planner, monkeypatch):
    planner.conversation.reset()
    monkeypatch.setenv("MONDAY_INTELLIGENCE", "on")
    monkeypatch.setenv("MONDAY_WEB", "on")
    monkeypatch.setenv("MONDAY_REMOTE_LLM", "off")
    monkeypatch.setattr(planner.router, "remote", None)
    local = Mock(model="test")
    local.choose.return_value = LlmChoice(text="fixture", model="test")
    monkeypatch.setattr(planner.router, "llm", local)


@pytest.mark.parametrize("prompt,rubric", ANSWERS)
def test_answer_route(planner, prompt, rubric):
    d = planner.router.route(prompt)
    assert d.stage == "llm_answer" or (d.skill and d.skill.name in {"calculate", "weather"})
    if d.stage == "llm_answer":
        assert planner.router.llm.choose.call_args.kwargs["direct_answer"], rubric


@pytest.mark.parametrize("prompt,reply,follow,first,second", FOLLOWUPS)
def test_revision_inputs(planner, prompt, reply, follow, first, second):
    planner._remember_turn(prompt, reply)
    result = planner.process_command(follow)["execution_result"]
    if follow.startswith("Which one"):
        assert first in result["message"] and result["evidence"]["kind"] == "system_query"
        assert not planner.router.llm.choose.called
        return
    kwargs = planner.router.llm.choose.call_args.kwargs
    assert kwargs["direct_answer"]
    assert kwargs["history"][-1]["content"] == reply
    assert all(x in reply for x in [first, second])


@pytest.mark.parametrize("subject,answer,kind", EVIDENCE)
def test_source_retrieval(planner, tmp_path, monkeypatch, subject, answer, kind):
    prompt = f"Where is the {subject}?"
    path = tmp_path / "schedule.txt"
    if kind == "web":
        monkeypatch.setattr(planner.browser_agent, "web_search", lambda *a, **k: {
            "results": [dict(url="https://example.com", title="Example", snippet="unrelated")]})
        monkeypatch.setattr(retrieval, "read_page", lambda url: (f"{subject} in {answer}.", "2026-02-01"))
        result = planner.process_command("/web " + prompt)["execution_result"]
        assert result["sources"][0]["url"] in result["message"]
    else:
        path.write_text("The garden is open." if kind == "missing" else f"The {subject} is in {answer}.")
        result = planner.document_agent.ask_document_question(filepath=path, question=prompt)
        if kind == "missing":
            assert result.get("error") == "NO_MATCHING_PASSAGE"
            return
        assert path.name in result["message"]
    assert answer in result["message"]


@pytest.mark.parametrize("command,skill,expected", ACTIONS)
def test_action_result(planner, monkeypatch, command, skill, expected):
    volume = Mock(return_value={"success": True, "message": "fixture"})
    monkeypatch.setattr(planner.computer_agent, "set_system_volume", volume)
    result = planner.process_command(command)["execution_result"]
    assert result["skill"] == skill
    if skill == "set_volume":
        volume.assert_called_once_with(expected)
    else:
        assert result["result"] == expected


@pytest.mark.parametrize("scope,goal", PLANS)
def test_plan_state(planner, tmp_path, monkeypatch, scope, goal):
    monkeypatch.setattr("agents.comms_agent.STAGING_DIR", tmp_path)
    monkeypatch.setattr(workflows, "folders", lambda: {scope.lower(): tmp_path})
    monkeypatch.setattr(planner.comms_agent, "send_email", lambda *a, **k: pytest.fail("unexpected send"))
    for i in range(2):
        path = tmp_path / f"{i}.txt"
        path.write_text(f"The project milestone is release {i}.")
        os.utime(path, (100000+i, 100000+i))
    if goal in {"compare", "note"}:
        prompt = f"compare my two latest reports in {scope}"
        if goal == "note":
            prompt += " and save a note"
        result = planner.process_command(prompt)["execution_result"]
        assert result["success"] and len(result["trace"]) == 2
        if goal == "note":
            assert result["evidence"]["kind"] == "record_stored"
    else:
        draft = Mock(return_value={
            "success": True, "draft_id": "draft-test", "draft_location": "local"
        })
        monkeypatch.setattr(planner.comms_agent, "draft_email", draft)
        prompt = f"find my newest report in {scope} and draft an email to test@example.org"
        result = planner.process_command(prompt)["execution_result"]
        assert result["state"] == "drafted"
        assert draft.call_args.kwargs.get("local_only", False) is False
        assert "release 1" in result["body"] and "release 0" not in result["body"]
        if goal == "cancel":
            assert planner.process_command("send it")["execution_result"]["awaiting_send_confirmation"]
            assert planner.process_command("no")["execution_result"]["cancelled"]
        if goal == "change":
            path.write_text("This document now has different contents.")
            assert not planner.process_command("send the draft")["execution_result"]["success"]


@pytest.mark.parametrize("prefix,action", NEGATIVES)
def test_instructions_are_text_only(planner, prefix, action):
    d = planner.router.route(prefix + action, intent="document_intel", confidence=.99)
    assert d.stage == "llm_answer" and d.skill is None
    assert planner.router.llm.choose.call_args.kwargs["direct_answer"]
