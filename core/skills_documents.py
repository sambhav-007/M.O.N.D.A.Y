"""
M.O.N.D.A.Y. — tranche 9: asking questions of your own documents.

ROADMAP Phase 12, first slice. The retrieval was already built and **could not
be reached**: `DocumentAgent.rag_search` and `DocumentAgent.ask_document_question`
have been implemented for weeks, and no skill exposed either of them, so nothing
a user could type arrived there. `summarize_document` was the only door into that
agent, and it summarises — it does not answer.

That is a different defect from the ones this repository usually finds. Nothing
here lied; a capability simply had no entrance. It is worth naming because the
skill registry is the only map of what MONDAY can do, and a function absent from
it does not exist as far as any user, the classifier, or stage 3 is concerned.

What it does
------------
`rag_search` chunks a document into ~300-word passages, scores them against the
question with TF-IDF cosine similarity, and returns the best few *with their
source*. This tranche exposes that as:

* **`ask_document`** — a question against one named file, answered from the
  passages, with the file and passage count named.
* **`search_documents`** — the same retrieval across the files a folder holds,
  for "which of my notes mentions the deadline".

What it will not claim
----------------------
The passages are **retrieved, not reasoned over**. Without a language model this
returns the most relevant parts of the document and says so; it does not
synthesise an answer and then present it as the document's. `DocumentAgent`
reaches `TriModelCognitiveEngine` when a Gemini key is configured, and when it
does the reply is generated — the message says which happened, because "your
report says X" and "the most relevant passage is X" are different claims.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

from core.contracts import AgentResult, FileCollectionRead, FileRead, SystemQuery
from core import skills_desktop as desktop
from core.skills import Skill, SkillRegistry

#: Extensions `DocumentAgent.read_document_text` can actually read. A folder
#: search that opened .exe files would waste its budget on binary noise.
_READABLE = {".txt", ".md", ".pdf", ".csv", ".json", ".log", ".rst", ".docx"}

def readable_documents(folder: Path) -> List[Path]:
    """Find every supported document below one selected folder, without following links."""
    found = []
    if desktop.is_link(folder):
        return found

    def raise_walk_error(error: OSError) -> None:
        raise error

    for current, directories, filenames in os.walk(
        folder, followlinks=False, onerror=raise_walk_error
    ):
        current_path = Path(current)
        directories[:] = sorted(
            name for name in directories
            if not name.startswith(".") and not desktop.is_link(current_path / name)
        )
        for name in sorted(filenames):
            entry = current_path / name
            if name.startswith(".") or desktop.is_link(entry) or entry.suffix.lower() not in _READABLE:
                continue
            if entry.is_file():
                found.append(entry)
    return found


def _contains(path, phrase, agent):
    """Stream text with overlap. Only structured formats require a parser."""
    from core.providers import cancelled
    if path.suffix.lower() in {".docx", ".pdf"}:
        ok, text, _ = agent.read_document_text(path)
        if not ok:
            raise OSError("Document extraction failed")
        return phrase in text.casefold()
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        overlap = ""
        while not cancelled() and (chunk := stream.read(65536)):
            text = overlap + chunk.casefold()
            if phrase in text:
                return True
            overlap = text[1-len(phrase):] if len(phrase) > 1 else ""
    return False


def search_drive_contents(agent, question):
    """Explicit, cancellable local search. Retain only matching paths for display."""
    from core.providers import cancelled

    phrase = question.strip().strip("\"'").strip().casefold()
    if not phrase:
        return AgentResult.failed("Which text should I find?", error="NEEDS_INPUT").as_dict()
    try:
        roots = desktop._search_roots()
    except OSError:
        return AgentResult.failed("Unable to enumerate local drives.", error="DRIVES_UNAVAILABLE").as_dict()
    count = errors = matches = 0
    paths = []

    def unreadable(_):
        nonlocal errors
        errors += 1

    def permitted(path):
        name = path.name.casefold()
        if name.startswith(".") or name in desktop._SKIP_DIRS_CASEFOLD:
            return False
        try:
            return not desktop.is_link(path)
        except OSError as exc:
            unreadable(exc)
            return False

    for root in roots:
        if cancelled():
            break
        if not permitted(root):
            continue
        for current, dirs, files in os.walk(root, onerror=unreadable, followlinks=False):
            if cancelled():
                break
            directory = Path(current)
            # Overlapping user folders are walked independently exactly once.
            dirs[:] = [d for d in dirs if directory / d not in roots and permitted(directory / d)]
            for name in files:
                if cancelled():
                    break
                path = directory / name
                if (path.suffix.casefold() not in _READABLE or name.casefold() in desktop._SKIP_FILE_NAMES
                        or any(marker in name.casefold() for marker in desktop._SENSITIVE_FILE_MARKERS)
                        or not permitted(path)):
                    continue
                try:
                    if not path.is_file():
                        continue
                    found = _contains(path, phrase, agent)
                except OSError as exc:
                    unreadable(exc)
                    continue
                count += 1
                if found:
                    matches += 1
                    if len(paths) < 50:
                        paths.append(str(path))

    data = dict(documents_read=count, inaccessible=errors, matches=matches, paths=paths)
    if cancelled():
        return AgentResult.failed(f"Stopped after {count} documents.", error="CANCELLED", data=data).as_dict()
    message = f"{matches} matches in {count} documents. {errors} entries could not be read."
    if matches > len(paths):
        message += f" Showing the first {len(paths)} paths."
    if not count and errors:
        return AgentResult.failed(message, error="NO_READABLE_DOCUMENTS", data=data).as_dict()
    return AgentResult.ok("\n".join([message, *paths]), data=data, evidence=SystemQuery(
        source="Local document content search", detail=f"{count} readable documents")).as_dict()


def register_document_skills(registry: SkillRegistry, planner: Any) -> None:
    """Registers document question-answering and folder-wide retrieval."""

    agent = planner.document_agent

    registry.register(Skill(
        name="search_drive_contents",
        description="read supported documents in user folders and on local fixed drives for a text match",
        patterns=["search all drives for {question}", "search my computer for text {question}"],
        required=("question",), tier=1, offline=True, llm_reachable=False,
        read_only=True, requires_write_approval=True,
        handler=lambda question="", **_: search_drive_contents(agent, question),
    ))

    #: Filled in below, once `search_documents` exists. `ask_document` is
    #: defined first and needs to hand a directory over to it — a pattern cannot
    #: tell a folder from a file, only the filesystem can.
    folder_search: List[Any] = []

    # ── One document ─────────────────────────────────────────────────────────
    def ask_document(question: str = "", path: str = "", **_: Any) -> Dict[str, Any]:
        question = (question or "").strip().strip("\"'")
        path = (path or "").strip().strip("\"'")

        if not question or not path:
            return AgentResult.failed(
                "Ask it like: 'what does report.pdf say about the deadline'.",
                error="DOCUMENT_QA_INCOMPLETE",
            ).as_dict()

        target = Path(path).expanduser()
        if target.is_dir():
            # "search <folder> for <thing>" is the folder search wearing this
            # skill's pattern. Reading a directory as a document produced
            # "[Errno 13] Permission denied", which told the user nothing.
            return folder_search[0](question=question, folder=str(target))
        if not target.exists():
            # The same guard `summarize_document` needed: the agent below treats
            # an unreadable path as raw text, so a missing file would otherwise
            # be "answered" out of its own filename.
            return AgentResult.failed(
                f"I can't find '{path}'. Give me a path that exists.",
                error="DOCUMENT_NOT_FOUND",
                data={"path": path},
            ).as_dict()

        return agent.ask_document_question(question=question, filepath=str(target))

    registry.register(Skill(
        name="ask_document", required=("path", "question"), output_type="passages",
        read_only=True,
        description="Answer a question from inside one named document, quoting the passages it found",
        patterns=[
            "[(what|whats|what's)] does {path} say about {question}",
            "[(what|whats|what's)] does {path} say on {question}",
            "ask {path} about {question}",
            "in {path} [(what|whats|what's)] {question}",
            "search {path} for {question}",
            "find {question} in {path}",
            "look up {question} in {path}",
            "according to {path} {question}",
        ],
        handler=ask_document,
        tier=1,
        offline=True,
    ))

    # ── A folder of documents ────────────────────────────────────────────────
    def search_documents(question: str = "", folder: str = "", **_: Any) -> Dict[str, Any]:
        question = (question or "").strip().strip("\"'")
        if not question:
            return AgentResult.failed(
                "What should I look for? Try 'search my documents for the deadline'.",
                error="DOCUMENT_SEARCH_NO_QUERY",
            ).as_dict()

        folder = (folder or "").strip().strip("\"'")
        directory = Path(folder).expanduser() if folder else Path.home() / "Documents"
        if not directory.exists() or not directory.is_dir():
            return AgentResult.failed(
                f"'{directory}' is not a folder I can read.",
                error="DOCUMENT_FOLDER_NOT_FOUND",
                data={"folder": str(directory)},
            ).as_dict()

        try:
            documents = readable_documents(directory)
        except OSError as exc:
            return AgentResult.failed(
                f"I couldn't finish reading the selected folder: {exc}",
                error="DOCUMENT_SCAN_FAILED",
                data={"folder": str(directory)},
            ).as_dict()
        if not documents:
            return AgentResult.failed(
                f"No readable documents in {directory} — I look for "
                f"{', '.join(sorted(_READABLE))}.",
                error="NO_DOCUMENTS",
                data={"folder": str(directory)},
            ).as_dict()

        result = agent.rag_search(question, document_paths=documents)
        passages = result.get("results", []) if isinstance(result, dict) else []
        if not passages:
            return AgentResult.failed(
                f"Nothing in those {len(documents)} documents matched '{question}'.",
                error="NO_MATCHING_PASSAGE",
                data={"folder": str(directory), "documents_read": len(documents)},
            ).as_dict()

        lines = []
        for passage in passages[:3]:
            source = passage.get("path") or passage.get("source") or passage.get("document") or "?"
            excerpt = str(passage.get("excerpt", ""))[:220].replace("\n", " ")
            lines.append(f"  • {source}: …{excerpt}…")

        return AgentResult.ok(
            f"📚 Best matches for '{question}' across {len(documents)} documents:\n"
            + "\n".join(lines)
            + "\n  These are the passages that matched — not a summary of them.",
            evidence=FileCollectionRead(
                path=str(directory),
                files=[str(document) for document in documents],
                bytes_read=sum(_size(d) for d in documents),
            ),
            data={
                "question": question,
                "folder": str(directory),
                "documents_read": len(documents),
                "passages": len(passages), "sources": passages,
                "paths": list(dict.fromkeys(p.get("path") or str(directory / p["document"]) for p in passages)),
                "speech": f"{len(passages)} passages across {len(documents)} documents.",
            },
        ).as_dict()

    folder_search.append(search_documents)

    registry.register(Skill(
        name="search_documents",
        read_only=True,
        description="Search every readable document under a selected folder and quote matching passages",
        patterns=[
            "search my documents for {question}",
            "search [(the|my)] (documents|notes|files) for {question}",
            "[(which|what)] (document|file|note) mentions {question}",
            "[(which|what)] of my (documents|notes|files) mentions {question}",
            "look through my (documents|notes|files) for {question}",
            "find {question} in my (documents|notes|files)",
            "search {folder} for {question}",
        ],
        handler=search_documents,
        tier=1,
        offline=True,
    ))


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0
