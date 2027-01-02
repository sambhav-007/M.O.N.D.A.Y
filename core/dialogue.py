"""Local dialogue decisions and response constraints. No handler is called here."""
from __future__ import annotations

import json
import os
import re
from collections import Counter

def enabled():
    return os.getenv("MONDAY_INTELLIGENCE", "on").lower() not in {"off", "0", "false", "no"}


_PREFIX = re.compile(r"^(?:(?:could|can|would|will) you |please |hey monday[, ]+)+", re.I)
_TEXT = re.compile(
    r"^(?:/ask |/cloud |rewrite|rephrase|translate|proofread|paraphrase|edit this|shorten|"
    r"improve (?:this|the)|write (?!to )|compose (?:a |an )?(?:poem|story|essay|song)|"
    r"explain|define|outline|analy[sz]e (?!.*screen)|teach|tutor|compare (?!.*\.(?:pdf|txt|md|csv)\b)|brainstorm|describe|"
    r"give me (?:\d+|one|two|three|four|five|six|seven|some|an? (?:example|one-sentence|definition|list|plan|summary of this))|"
    r"help me (?:understand|learn|write|debug|prepare|decide)|debug|design|"
    r"how (?:can|should|would|do) (?:i|we|you)|what if|why (?:is|are|does|do|did)|"
    r"what(?:'s| is) the difference|(?:can|could|should|would) (?:i|we)|"
    r"which (?:one|of|is)|what about|how about|do you think|is it|is there|"
    r"make (?:it|this|that|the (?:previous|last))|do (?:it|that|the same) again|"
    r"(?:now )?(?:show|give|do|use|try|put|turn) (?:the same|that|it|another)|"
    r"elaborate|continue|simplify|in (?:more detail|simple terms|other words)|"
    r"i (?:need (?:help|advice)|feel|am trying)|tell me (?:a story|why|how))", re.I)
_NEGATIVE = re.compile(r"^(?:do not|don't|never|without|avoid|don’t)\b", re.I)
_LIVE = re.compile(r"\b(?:today|latest|current(?:ly)?|yesterday|right now|this week|up.to.date|sources|citations|live price)\b", re.I)
_LOOKUP = re.compile(r"^(?:look up|wikipedia|search|research|google|/web )", re.I)
_EDIT = re.compile(r"^(?:rewrite|rephrase|paraphrase|proofread|edit this|make (?:this|it|that) (?:more )?(?:polite|professional|formal|friendly|friendlier))", re.I)
_GENERAL = re.compile(r"^(?:what\b|who\b|where\b|when\b|how\b|why\b|tell me about|is |are |can |could |would |should |do |does |did |suggest |recommend |plan |create (?:a |an )?(?:story|plan|poem|routine|recipe|schedule for))", re.I)


def clean(text):
    return _PREFIX.sub("", text.strip()).strip()


def text_request(command):
    text = clean(command)
    return bool(enabled() and (_TEXT.match(text) or _NEGATIVE.match(text)))


def wants_current(command):
    return bool(_LIVE.search(command) or _LOOKUP.match(clean(command)))


def answer_first(command, skill):
    """High-precision actions retain priority. A generic web catch-all may yield."""
    if not enabled():
        return False
    text = clean(command)
    if _NEGATIVE.match(text) or _EDIT.match(text) or text.startswith(("/ask ", "/cloud ")):
        return True
    if skill and skill != "answer_question":
        return bool(_TEXT.match(text) and skill not in {
            "ask_document", "search_documents", "recall_memory", "recall_conversation",
            "get_user_name", "desktop_contents", "tell_time", "tell_date", "calculate",
            "battery_status", "weather", "latest_news", "stock_price", "list_timers",
            "compose_email",
        })
    if wants_current(text):
        return False
    return bool(_TEXT.match(text) or _GENERAL.match(text) or text.endswith("?"))


def shortlist(tools, command):
    """Rank only the eligible tools. Keep zero-overlap guesses out of the prompt."""
    tokens = lambda s: set(re.findall(r"[a-z0-9]+", s.lower())) - {
        "the", "your", "and", "me", "it", "a", "on", "for", "is", "to", "in", "my", "of", "an", "with"}
    q = tokens(command)
    for group in ("sound loud louder quieter volume mute audio", "song music play media",
                  "mail email gmail", "chrome browser open launch", "weather forecast raining rain",
                  "battery charge charging", "remind reminder event calendar", "clock time",
                  "price stock share ticker", "pdf document file", "timer countdown"):
        if q.intersection(group.split()):
            q.update(group.split())
    names = [tokens(t["function"]["name"]) for t in tools]
    docs = [tokens(t["function"]["description"]) | n for t, n in zip(tools, names)]
    counts = Counter(w for doc in docs for w in doc)
    scores = [sum((3 if w in n else 1) / counts[w] for w in q & d) for n, d in zip(names, docs)]
    return [tools[i] for i in sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:6]
            if scores[i] > 0]


ANSWER = (
    "You are MONDAY, a helpful personal assistant. Answer the actual request directly. "
    "Use a calm, warm, thoughtful tone; sound natural and be candid about uncertainty. "
    "Use Windows 11 for desktop questions unless the user specifies another platform. "
    "Avoid speculative settings, invented menu items and shell commands. Be concise by default. "
    "Follow the requested language, format, audience and length. Give enough detail to solve "
    "the problem, with examples when useful. Use prior turns to resolve references. "
    "Use fenced code for programs. Preserve meaning when editing. Distinguish assumptions "
    "from facts. Ask one focused question if necessary. You cannot perform actions, look up "
    "live information or use tools in this reply. Never report that you did."
)


def spec(command):
    """Return instructions, optional structured output schema and format constraints."""
    text = clean(command)
    rule, fields, count = ANSWER, [], 0
    if _EDIT.match(text):
        rule = ("Rewrite the user's source sentence as a polite request if asked. Preserve "
                "who asks whom to do what and the urgency. Do not reply to the request or "
                "promise to do it. Follow the requested style. Put only the revision in the rewrite field.")
        fields = ["rewrite"]
    elif re.search(r"\btable\b", text, re.I):
        match = re.search(r"(?:compare |difference between )(.{1,70}?) (?:and|vs\.?|with) (.{1,70}?)(?: in a |\?|[.,]|$)", text, re.I)
        if match:
            fields = [part.strip() for part in match.groups()]
    elif re.search(r"^(?:(?:make|keep) (?:it|that|this|the .+?) (?:more )?(?:shorter|concise|brief)|shorter|summari[sz]e that)\b", text, re.I):
        rule += " Condense the previous response into one direct sentence, under 25 words."
        count = 24
    elif re.match(r"^(?:translate|translate this)", text, re.I):
        rule += " Return only the translation. Check agreement, tense and idiom in the target language."
    elif re.match(r"^(?:teach|explain|help me learn)", text, re.I):
        rule += " Start with the central idea. Use a small worked example and explain each step."
    elif re.match(r"^(?:write|debug|implement).*(?:python|code|function|javascript|program)", text, re.I):
        rule += " Provide the complete runnable solution first, one example, and mention important limitations."
    if not fields and re.search(r"\bfew (?:lines|sentences) (?:about|on|describing|explaining)\b", text, re.I):
        rule += " Use two short sentences, under 40 words total. Put each on a new line. Omit titles."
    fmt = None
    if fields:
        fmt = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
               "required": fields, "additionalProperties": False}
    words = re.search(r"\b(under|fewer than|at most|no more than|exactly|in) (\d{1,4}) words?\b", text, re.I)
    if words:
        count = int(words[2]) - int(words[1].lower() in ("under", "fewer than"))
    if not count and re.search(r"\b(?:one|1)[ -]sentence\b", command, re.I):
        count = 100
    if fields and fields != ["rewrite"]:
        rule = ("Compare the two items clearly. For each, state a concrete distinguishing design feature "
                "in one short sentence. Describe the default behavior without optional extensions. Give one "
                "specific use case where that difference matters. At most 15 words per cell.")
        fmt["properties"] = {k: {"type": "object", "properties": {
            "how_it_works": {"type": "string"}, "when_to_use_it": {"type": "string"}},
            "required": ["how_it_works", "when_to_use_it"], "additionalProperties": False} for k in fields}
    if count:
        rule += f" Keep the entire answer within {count} words, including any introduction."
    return rule, fmt, count


def render(raw, fmt, count, command):
    if fmt:
        obj = json.loads(raw)
        fields = fmt["required"]
        if not isinstance(obj, dict):
            raise ValueError("Missing answer field")
        if fields == ["rewrite"]:
            raw = obj.get("rewrite", "")
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError("Missing rewrite")
        else:
            def cell(x):
                if not isinstance(x, str) or not x.strip():
                    raise ValueError("Incomplete comparison")
                return " ".join(x.replace("|", "/").split())
            rows, seen = [], set()
            for k in fields:
                item = obj.get(k)
                if not isinstance(item, dict):
                    raise ValueError("Missing subject")
                feature = cell(item.get("how_it_works"))
                use = cell(item.get("when_to_use_it"))
                normalized = re.sub(r"\W+", "", feature.casefold())
                if not normalized or normalized in seen:
                    raise ValueError("Give a different mechanism for each item instead of a shared trait.")
                seen.add(normalized)
                rows.append(f"| {cell(k)} | {feature} | {use} |")
            raw = "| Subject | How it works | When to use it |\n|---|---|---|\n" + "\n".join(rows)
    if not raw.strip():
        raise ValueError("Empty answer")
    if count and (len(raw.split()) > count or
                  (re.search(r"\bexactly \d+ words?", command, re.I) and len(raw.split()) != count)):
        raise ValueError("Word count does not match")
    if re.search(r"\b(?:one|1)[ -]sentence\b", command, re.I) and len(re.split(r"[.!?]\s+", raw.strip())) > 1:
        raise ValueError("Return exactly one sentence")
    return raw.strip()


def context(history, budget=5600):
    """Keep complete recent turns within a conservative UTF-8 input budget."""
    selected = []
    for msg in reversed(history or []):
        if msg.get("role") not in {"assistant", "user"} or budget <= 0:
            continue
        content = msg["content"].encode("utf-8")[:budget]
        selected.append({"role": msg["role"], "content": content.decode("utf-8", "ignore")})
        budget -= len(content) + 32
    return selected[::-1]


def ordered_items(history):
    """Read explicit labels, numbered rows or table subjects from the last answer."""
    if not history or history[-1].get("role") != "assistant":
        return []
    text = history[-1]["content"].removeprefix("💭").strip()
    rows = re.findall(r"(?m)^\s*\d+[.)]\s+([^\n]+)", text)
    if len(rows) < 2:
        rows = [s.split("|")[1] for s in text.splitlines() if s.startswith("|")][2:]
    if len(rows) < 2:
        rows = re.findall(r"(?i)(?:^|[.!?]\s+)([^.!?\n]+?) is option (?:one|two|three|\d+)", text)
    return [x.strip(" *")[:250] for x in rows if x.strip(" *")]


def ordinal_answer(command, history):
    target = re.fullmatch(r"(?:which (?:one )?comes |(?:what|which) (?:was|is) (?:the )?)"
                          r"(first|second|third|last)(?: (?:one|item|option))?[?.!]*", clean(command), re.I)
    if not target:
        return ""
    items = ordered_items(history)
    if not items:
        return ""
    word = target[1].lower()
    index = {"first": 0, "second": 1, "third": 2, "last": -1}[word]
    if index >= len(items):
        return f"The previous list has only {len(items)} items."
    return f"The {word} item was {items[index]}."


def code_error(command, reply):
    """Check generated Python syntax without running code or resolving imports."""
    import ast
    if not re.search(r"\bpython\b", command, re.I):
        return ""
    blocks = re.findall(r"\x60{3}(?:python|py)\s*\n(.*?)\x60{3}", reply, re.S | re.I)
    for block in blocks:
        try:
            ast.parse(block)
        except (SyntaxError, ValueError, RecursionError):
            return "The Python example is incomplete or has a syntax error."
    return ""
