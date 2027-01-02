"""Collect public /web evidence, then score independently reviewed results."""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

# Keep the reference answers out of the request sent to the search service.
CASES = [
    ("What is the capital of Japan?", "Tokyo"),
    ("Which country is home to Machu Picchu?", "Peru"),
    ("Who wrote Pride and Prejudice?", "Jane Austen"),
    ("Which planet is closest to the Sun?", "Mercury"),
    ("What element has the chemical symbol Fe?", "Iron"),
    ("Who invented the World Wide Web?", "Tim Berners-Lee"),
    ("When did Apollo 11 land on the Moon?", "20 July 1969"),
    ("What is the SI unit of electric current?", "ampere"),
    ("What does HTML stand for?", "HyperText Markup Language"),
    ("What is the smallest prime number?", "2"),
    ("What is the latest stable Python release?", "Check python.org/downloads on collection date"),
    ("What is the most recent Firefox release?", "Check Mozilla release notes on collection date"),
]


def collect(path):
    from agents.browser_agent import BrowserAgent
    from core.retrieval import research

    rows = []
    browser = BrowserAgent()
    for question, reference in CASES:
        result = research(browser, question, lambda *_: None)
        sources = result.get("sources", [])
        rows.append(dict(question=question, reference=reference, response=result["message"],
                         checked_on=result.get("checked_on"), error=result.get("error"),
                         correct=None, sources=[dict(s, supports=None, authoritative=None) for s in sources]))
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(question, len(sources), result.get("error", ""), flush=True)


def score(rows):
    if [(r["question"], r["reference"]) for r in rows] != CASES:
        raise ValueError("Review the complete question set in the original order.")
    sources = [s for r in rows for s in r["sources"]]
    def marks(items, key):
        if any(type(i[key]) is not bool for i in items):
            raise ValueError(f"Missing review for {key}. Use true or false.")
        return [sum(i[key] for i in items), len(items)]
    ages = [(date.fromisoformat(r["checked_on"]) - date.fromisoformat(s["date"])).days
            for r in rows for s in r["sources"] if s["date"]]
    answered = [r for r in rows if r["sources"] and not r["error"]]
    return {"answered": [len(answered), len(rows)], "correct": [marks(answered, "correct")[0], len(rows)],
            "supporting_citations": marks(sources, "supports"),
            "authoritative_sources": marks(sources, "authoritative"),
            "publication_date_known": [len(ages), len(sources)],
            "published_within_365_days": [sum(0 <= age <= 365 for age in ages), len(sources)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path)
    mode.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.collect:
        if args.collect.exists():
            parser.error("Choose a new output path to preserve any previous reviews.")
        collect(args.collect)
    else:
        print(json.dumps(score(json.loads(args.score.read_text(encoding="utf-8"))), indent=2))
