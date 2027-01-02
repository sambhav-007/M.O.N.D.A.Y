from unittest.mock import Mock

import pytest

from core import retrieval
from reports.web_quality import CASES, score


def test_search_fallback_ranks_articles_and_preserves_attribution(monkeypatch):
    browser = Mock()
    browser.web_search.return_value = {
        "provider": "wikipedia",
        "results": [{"title": "Capital punishment", "url": "https://en.wikipedia.org/wiki/Capital_punishment",
                     "snippet": "Capital punishment in Japan."}],
    }
    response = Mock()
    response.json.return_value = {"query": {"pages": [
        {"title": "Capital punishment", "extract": "The death penalty is used in some countries."},
        {"title": "Capital of Japan", "extract": "Tokyo is the capital of Japan."},
    ]}}
    fetch = Mock(return_value=response)
    monkeypatch.setattr(retrieval.httpx, "get", fetch)
    monkeypatch.setenv("MONDAY_WEB", "on")
    result = retrieval.research(browser, CASES[0][0], lambda *_: None)
    assert result["sources"][0]["title"] == "Capital of Japan"
    assert result["distinct_domains"] == 1
    assert result["independently_corroborated"] is False
    assert result["sources"][0]["date"] == ""
    assert "Japan" in fetch.call_args.kwargs["params"]["titles"].split("|")
    assert fetch.call_count == 1


def test_reviews_require_complete_judgements_and_count_unanswered_cases():
    rows = [dict(question=q, reference=a, checked_on="2027-01-02", sources=[], error="NO_SOURCES")
            for q, a in CASES]
    rows[0].update(error=None, correct=True, sources=[
        dict(supports=True, authoritative=False, date="2026-10-01"),
        dict(supports=False, authoritative=True, date=""),
    ])
    result = score(rows)
    assert result["correct"] == [1, len(CASES)]
    assert result["supporting_citations"] == [1, 2]
    assert result["authoritative_sources"] == [1, 2]
    assert result["published_within_365_days"] == [1, 2]
    rows[0]["sources"][1]["supports"] = None
    with pytest.raises(ValueError, match="Missing review"):
        score(rows)
    with pytest.raises(ValueError, match="complete question set"):
        score(rows[:-1])
