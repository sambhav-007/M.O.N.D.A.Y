"""Re-run the conversation probe without executing skills or sending private data.

py -3.12 -m reports.intelligence_eval --model llama3.2:3b --model llama3.1:8b
"""
import argparse
import json
from pathlib import Path
from time import monotonic
from unittest.mock import Mock

import joblib

from core.llm import LlmStage
from core.providers import request_state
from core.router import Router
from core.sessions import Conversation
from core.skills_builtin import build_builtin_registry
from ml.intent_classifier import predict_intent

ROOT = Path(__file__).resolve().parents[1]


def inputs():
    lines = (ROOT / "reports/conversation_probe.md").read_text(encoding="utf-8").splitlines()
    prompts = [s.split("|")[2].strip() for s in lines
               if s.startswith("| ") and s.split("|")[1].strip().isdigit()]
    history = []
    for line in lines:
        if line.startswith("> ") and " — " in line:
            role, content = line[2:].split(" — ", 1)
            history.append(dict(role=role.lower(), content=content))
    assert len(prompts) == 16 and len(history) == 2
    return prompts, history


def run(models, ids, repeats):
    prompts, history = inputs()
    registry = build_builtin_registry(Mock())
    classifier = joblib.load(ROOT / "models/intent_classifier.joblib")
    for model in models:
        llm = LlmStage(registry, model=model, host="http://127.0.0.1:11434") if model else None
        router = Router(registry, llm=llm)
        for trial in range(repeats):
            for i in ids:
                cmd = prompts[i-1]
                state = Conversation("benchmark")
                token = request_state.set(state)
                try:
                    state.started = monotonic()
                    intent, score, _ = predict_intent(classifier, cmd)
                    d = router.route(cmd, intent, score, emit=lambda *_: None,
                                     history=history if i in (11, 12) else [])
                    elapsed = round((monotonic() - state.started) * 1000)
                finally:
                    request_state.reset(token)
                yield dict(model=model, trial=trial, id=i, stage=d.stage,
                           skill=d.skill.name if d.skill else None, arguments=d.slots,
                           answer=d.answer, total_ms=elapsed, **state.metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append")
    parser.add_argument("--ids", nargs="+", type=int, default=list(range(1, 17)), choices=range(1, 17))
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = []
    for row in run(args.model or [""], args.ids, args.repeat):
        print(row["model"], row["id"], row["stage"], row["skill"], row["total_ms"], flush=True)
        rows.append(row)
        if args.output:
            args.output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
