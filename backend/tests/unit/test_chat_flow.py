import asyncio
import json
import uuid
from contextlib import asynccontextmanager

from podflow.chat.evidence import EvidenceCitation, EvidenceClip
from podflow.chat.flow import Source, load_sources, run_retrieval
from podflow.security.html_fetch import FetchedHtml


def clip(name):
    citation = EvidenceCitation("artifact", "Artifact", "source", "Source", "scheduler works", ())
    return EvidenceClip(
        name, "artifact", "Artifact", "finding", None, "scheduler works", (citation,)
    )


class Provider:
    def __init__(self, scores):
        self.scores = iter(scores)

    async def generate_chat(self, *_args):
        score = next(self.scores)
        return json.dumps({"score": score, "supported": score >= 0.7})


def run(search_results, scores, sources=()):
    calls = []

    async def search(query):
        calls.append(query)
        return search_results[min(len(calls) - 1, len(search_results) - 1)]

    async def get_sources():
        return list(sources)

    result = asyncio.run(
        run_retrieval("How scheduler works?", 0.7, Provider(scores), search, get_sources)
    )
    return result, calls


def test_strong_evidence_skips_retries_and_fallback():
    result, calls = run([[clip("a")]], [0.9])
    assert result["supported"] and len(calls) == 1
    assert result["path"] == ["artifact"]


def test_retry_success_uses_new_result():
    result, calls = run([[clip("a")], [clip("b")]], [0.3, 0.9])
    assert result["supported"] and result["retry_count"] == 1
    assert result["evidence"][0].id == "b" and calls[0] != calls[1]


def test_local_model_assesses_only_bounded_evidence():
    class LocalProvider:
        max_evidence_clips = 2

        async def generate_chat(self, _system, prompt, _schema):
            assert len(json.loads(prompt)["evidence"]) <= 2
            return json.dumps({"score": 0.9, "supported": True})

    async def search(_query):
        return [
            EvidenceClip(
                f"evidence-{index}", "artifact", "Artifact", "finding", None, "text",
                (EvidenceCitation("artifact", "Artifact", "source", "Source",
                                  f"excerpt-{index}", ()),),
            )
            for index in range(8)
        ]

    async def sources():
        return []

    result = asyncio.run(run_retrieval("question", 0.7, LocalProvider(), search, sources))
    assert result["supported"]
    assert len(result["evidence"]) == 2


def test_repeated_results_stop_early():
    result, calls = run([[clip("a")]], [0.2])
    assert len(calls) == 2 and result["fallback"] == "insufficient"
    assert result["path"] == ["artifact", "retry", "saved_source", "live_page"]


def test_no_improvement_stops_early():
    result, calls = run([[clip("a")], [clip("b")]], [0.4, 0.3])
    assert len(calls) == 2 and not result["supported"]


def test_saved_pdf_fallback_has_exact_excerpt_and_page():
    source = Source(
        "artifact",
        "Artifact",
        "source",
        "PDF",
        "The scheduler works.",
        {"locators": [{"kind": "page", "page": 3, "start": 0, "end": 20}]},
        None,
    )
    result, _ = run([[]], [0.9], [source])
    citation = result["evidence"][0].citations[0]
    assert result["fallback"] == "saved_source"
    assert citation.excerpt == source.text
    assert citation.locators[0]["page"] == 3


def test_saved_browser_check_is_not_treated_as_source_evidence():
    from podflow.chat.flow import source_clips

    text = ("A quick browser check, then you’re on your way. "
            "This is a measure against bots and malicious requests. "
            "Your browser is given a calculation task.")
    source = Source("artifact", "Artifact", "source", "Study", text, {}, "https://example.com")
    assert source_clips(source) == []


def test_live_fallback_is_labelled(monkeypatch):
    async def fetch(url):
        assert url == "https://example.org"
        return FetchedHtml(url, b"<html></html>")

    async def parse(_body, _url):
        return "The scheduler works live."

    monkeypatch.setattr("podflow.chat.flow.fetch_source_html", fetch)
    monkeypatch.setattr("podflow.chat.flow._parse", parse)
    source = Source("artifact", "Artifact", "source", "Web", "", {}, "https://example.org")
    result, _ = run([[]], [0.9], [source])
    citation = result["evidence"][0].citations[0]
    assert result["fallback"] == "live_page"
    assert "live webpage" in citation.source_title
    assert citation.locators[0]["kind"] == "live_webpage"


def test_insufficient_stops_without_answer():
    result, _ = run([[]], [])
    assert not result["supported"] and result["fallback"] == "insufficient"


def test_overview_fallback_uses_saved_source_without_matching_question_terms():
    source = Source("artifact", "Artifact", "source", "Study", "Evidence about behavior.", {}, None)

    async def search(_query):
        return []

    async def sources():
        return [source]

    result = asyncio.run(run_retrieval(
        "what is there in the resource?", 0.7, Provider([0.9]), search, sources,
    ))
    assert result["supported"]
    assert result["fallback"] == "saved_source"
    assert result["evidence"][0].citations[0].excerpt == source.text


def test_overview_without_citable_evidence_remains_insufficient():
    async def search(_query):
        return []

    async def sources():
        return []

    result = asyncio.run(run_retrieval(
        "what is there in the resource?", 0.7, Provider([]), search, sources,
    ))
    assert not result["supported"]
    assert result["fallback"] == "insufficient"


def test_source_retry_excludes_previously_used_passages():
    source = Source("artifact", "Artifact", "source", "Study", "a" * 1500 + "b" * 100,
                    {}, None)

    async def search(_query):
        raise AssertionError("retry must start with sources")

    async def sources():
        return [source]

    result = asyncio.run(run_retrieval(
        "what is there in the resource?", 0.7, Provider([0.9]), search, sources,
        start_at_sources=True, exclude_ids=frozenset({"artifact:source:saved:0"}),
    ))
    assert result["supported"]
    assert result["evidence"][0].id == "artifact:source:saved:1500"


def test_scope_and_owner_are_applied_to_source_query(monkeypatch):
    statements = []

    class Rows:
        def all(self):
            return []

    class DB:
        async def execute(self, statement):
            statements.append(statement)
            return Rows()

    @asynccontextmanager
    async def transaction(_owner):
        yield DB()

    monkeypatch.setattr("podflow.chat.flow.owner_transaction", transaction)
    owner, pinned = uuid.uuid4(), uuid.uuid4()
    assert asyncio.run(load_sources(owner, (pinned,), {})) == []
    compiled = statements[0].compile()
    sql = str(compiled)
    assert "artifact_version_sources.artifact_version_id IN" in sql
    assert "knowledge_artifacts.owner_id =" in sql and "resources.owner_id =" in sql
    assert [pinned] in compiled.params.values() and owner in compiled.params.values()
