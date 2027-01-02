"""Inference policy shared by the router and standalone agents."""
import os
from contextvars import ContextVar
from functools import lru_cache
from time import monotonic
from urllib.parse import urlparse

# Bound by the planner for the duration of a request only.
request_state = ContextVar("monday_request", default=None)


def switch(key, default=False):
    return os.getenv(key, "on" if default else "off").strip().lower() in {"on", "true", "1", "yes"}


def remote_allowed(purpose="answer"):
    state = request_state.get()
    if state and state.private:
        return False
    return switch("MONDAY_REMOTE_LLM") and (
        purpose == "answer" or switch("MONDAY_SHARE_" + purpose.upper()))


def local_host(host):
    try:
        url = urlparse(host)
        return (url.scheme in {"http", "https"} and url.hostname in {"127.0.0.1", "localhost", "::1"}
                and not url.username and not url.password and url.path in {"", "/"}
                and not url.query and not url.fragment and "\\" not in host)
    except ValueError:
        return False


def cancelled():
    state = request_state.get()
    return state is not None and state.stop.is_set()


def metric(key, value=None):
    state = request_state.get()
    if state is not None:
        state.metrics[key] = value if value is not None else round((monotonic() - state.started) * 1000)


@lru_cache(maxsize=1)
def local_writer():
    from core.llm import LlmStage
    from core.skills import SkillRegistry
    return LlmStage(SkillRegistry())


def local_text(prompt):
    """Private inputs always stay local. Never pass model text to a skill."""
    if cancelled():
        return ""
    result = local_writer().choose(prompt, direct_answer=True)
    return result.text if result and not result.skill and not cancelled() else ""
