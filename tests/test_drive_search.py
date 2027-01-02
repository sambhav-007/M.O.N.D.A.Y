import zipfile

import pytest

from agents.document_agent import DocumentAgent
from core import skills_desktop, skills_documents
from core.planner import MasterPlanner


@pytest.mark.no_write_autoconfirm
def test_content_walk_requires_consent_and_reports_unique_paths(monkeypatch, tmp_path):
    nested = tmp_path / "notes"
    nested.mkdir()
    first = nested / "trip.md"
    first.write_text("a" * 65533 + "Return Flight", encoding="utf-8")
    (tmp_path / "secret_token.txt").write_text("return flight")
    (tmp_path / ".hidden.txt").write_text("return flight")
    calls = []
    monkeypatch.setattr(skills_desktop, "_search_roots", lambda: calls.append(True) or [nested, tmp_path])
    planner = MasterPlanner()
    planner.enable_voice = False
    prompt = planner.process_command("search all drives for return flight")["execution_result"]
    assert prompt["awaiting_write_approval"] and not calls
    result = planner.process_command("yes")["execution_result"]
    assert result["paths"] == [str(first)]
    assert result["documents_read"] == 1
    assert calls == [True]


def test_cancelled_walk_does_not_read(monkeypatch, tmp_path):
    monkeypatch.setattr(skills_desktop, "_search_roots", lambda: [tmp_path])
    monkeypatch.setattr("core.providers.cancelled", lambda: True)
    result = skills_documents.search_drive_contents(None, "test")
    assert result["error"] == "CANCELLED" and not result["documents_read"]


def test_docx_paragraphs_and_nested_sources(tmp_path):
    nested = tmp_path / "notes"
    nested.mkdir()
    path = nested / "plan.docx"
    with zipfile.ZipFile(path, "w") as doc:
        doc.writestr("word/document.xml", """
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body><w:p><w:r><w:t>Summ</w:t></w:r><w:r><w:t>er travel plans</w:t></w:r></w:p></w:body>
        </w:document>""")
    agent = DocumentAgent()
    assert agent.read_document_text(path) == (True, "Summer travel plans", "")
    result = agent.rag_search("summer travel", [path])
    assert result["results"][0]["path"] == str(path)
