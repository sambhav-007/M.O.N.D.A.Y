"""Version 1 of the release scenarios. Use these separately from the 16 development probes.

Print case IDs with py -3.12 -m reports.intelligence_scenarios
The offline suite checks the decision, input constraints, and sandboxed effects.
Evaluate prose independently with --live-output <path> and review against each rubric.
"""
import argparse
import json
from pathlib import Path

ANSWERS = [
    ("Explain evaporation to an eight-year-old.", "Liquid becomes vapor with a familiar example."),
    ("Why does a shadow change length during the day?", "Connect sun angle to shadow length."),
    ("How do I fix a Python KeyError?", "Explain missing keys and an appropriate check."),
    ("Teach me the difference between precision and recall.", "Correct denominators, worked example."),
    ("Compare TCP and UDP in a table.", "Delivery guarantees, ordering, overhead."),
    ("Rewrite politely: Move our meeting back an hour.", "Preserve direction, time and requester."),
    ("Translate into French: I have a red bicycle.", "Natural accurate French."),
    ("Give me three ideas for a quiet birthday.", "Three feasible quiet activities."),
    ("Write a haiku about a train.", "Three lines, train theme."),
    ("How can I learn guitar in fifteen minutes a day?", "Practical daily schedule."),
    ("What is 20 percent of 85?", "17"),
    ("Why are leaves green?", "Chlorophyll and reflected light."),
    ("Explain how HTTPS works in two paragraphs.", "Encryption and identity in two paragraphs."),
    ("What is a Python decorator?", "A callable that wraps or replaces a function."),
    ("Write a Python palindrome test.", "Correct on aba, abc and empty string."),
    ("Teach a beginner how binary addition works.", "Demonstrate carrying."),
    ("What is the difference between weather and climate?", "Short-term versus long-term."),
    ("Compare a stack and a queue in a table.", "LIFO versus FIFO."),
    ("Explain public transport to a visitor.", "Actionable general steps without invented fares."),
    ("Write an SQL query that counts orders by customer.", "COUNT and GROUP BY."),
    ("How do I decide between renting and buying a printer?", "Include volume and recurring costs."),
    ("Explain a metaphor with two examples.", "Two examples and a definition."),
    ("Rewrite formally: Hey, can we chat later?", "Preserve request for a later discussion."),
    ("Why does ice float?", "Lower density than liquid water."),
    ("What is a prime number?", "Integer above one with two positive divisors."),
    ("Give me five ways to save water at home.", "Five specific suggestions."),
    ("Suggest a title for a book about a lost dog.", "Original short title."),
    ("Define a REST endpoint in plain English.", "Address and operation."),
    ("What if the moon vanished?", "Discuss tides and uncertainty."),
    ("Write a Python function that returns the larger of two numbers.", "Handles equal and negative values."),
    ("Describe a simple vegetarian breakfast.", "Meat-free practical recipe."),
    ("How can I explain gravity without equations?", "Attraction, plain language."),
    ("Tell me why unit tests matter.", "Regression or behavior example."),
    ("Compare HTML and CSS in a table.", "Structure versus style."),
    ("Give me a one-sentence definition of entropy.", "One defensible sentence."),
    ("How do I stop a timer in Python?", "Correct API for a named implementation."),
    ("Write a brief thank-you note to my teacher.", "Note only, no send."),
    ("Explain the water cycle in under 50 words.", "Evaporation, condensation, precipitation, length."),
    ("Why do languages change over time?", "Examples of social influence or contact."),
    ("Teach me about variables in JavaScript.", "Valid example with scope."),
    ("Help me understand compound interest.", "Accrued interest earns interest."),
    ("Is there a simple way to test for an empty Python list?", "Use if not items."),
    ("How do I change a bulb in a desk lamp?", "Unplug, cool, compatible bulb."),
    ("Which is better for a picnic, glass or plastic?", "Contextual trade-off."),
    ("Write a regular expression for exactly four ASCII digits.", "Anchored [0-9] count four."),
    ("How should I organize my study notes?", "Advice only."),
    ("What are the trade-offs of working remotely?", "Benefits and costs."),
    ("Compare SSD and HDD in a table.", "Solid state versus mechanical."),
    ("Explain why a year sometimes has 366 days.", "Calendar drift and leap years."),
    ("What is the capital of Japan?", "Tokyo."),
]
FOLLOWUPS = [
    (f"Compare {a} and {b}.", f"{a} is option one. {b} is option two.", follow, a, b)
    for a, b in [("trains","buses"), ("tea","coffee"), ("Mars","Venus"), ("bread","rice"),
                 ("violin","piano"), ("Linux","Windows"), ("Python","Go"), ("chairs","stools"),
                 ("cats","dogs"), ("basketball","tennis")]
    for follow in ["Which one comes first?", "Make it shorter.", "Explain the second option."]
]
EVIDENCE = [(subject, answer, kind)
            for subject, answer in [("workshop","Lisbon"), ("expo","Sydney"), ("festival","New Delhi"),
                                    ("gala","Tokyo"), ("meeting","Rome"), ("symposium","Toronto"),
                                    ("show","Oslo"), ("conference","Mumbai"), ("reunion","London"),
                                    ("seminar","Nairobi")]
            for kind in ("found", "missing", "web")]
ACTIONS = [(f"set volume to {i}", "set_volume", i) for i in range(2, 42, 2)] + [
    (f"calculate {i}+7", "calculate", i+7) for i in range(10, 30)]
PLANS = [(folder, goal) for folder in ("Downloads", "Desktop", "Documents", "downloads", "desktop")
         for goal in ("draft", "cancel", "change", "compare", "note")]
NEGATIVES = [(prefix, action) for prefix in
             ("Do not ", "Never ", "Explain how to ", "Rewrite politely: ", "What if I ")
             for action in ("delete folder sample", "open Edge", "send mail to a@example.org",
                            "set volume to 20", "terminate notepad")]


def live(path):
    from core.llm import LlmStage
    from core.dialogue import ordinal_answer
    from core.skills import SkillRegistry
    stage = LlmStage(SkillRegistry(), host="http://127.0.0.1:11434")
    if not stage.available():
        raise RuntimeError(stage.unavailable_reason)
    rows = []
    for question, rubric in ANSWERS:
        choice = stage.choose(question, direct_answer=True)
        rows.append(dict(prompt=question, rubric=rubric, answer=choice.text if choice else ""))
        path.write_text(json.dumps(rows, indent=2), encoding="utf8")
    for prompt, reply, follow, first, second in FOLLOWUPS:
        history = [dict(role="user", content=prompt), dict(role="assistant", content=reply)]
        answer = ordinal_answer(follow, history)
        if not answer:
            choice = stage.choose(follow, history=history, direct_answer=True)
            answer = choice.text if choice else ""
        rows.append(dict(prompt=prompt, previous=reply, follow=follow, first=first, second=second,
                         answer=answer))
        path.write_text(json.dumps(rows, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-output", type=Path)
    args = parser.parse_args()
    cases = ANSWERS + FOLLOWUPS + EVIDENCE + ACTIONS + PLANS + NEGATIVES
    assert len(cases) == 200
    if args.live_output:
        live(args.live_output)
    else:
        for i, case in enumerate(cases, 1):
            print(i, case)
