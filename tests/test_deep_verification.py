"""Offline regression tests shared by both workflow 3 entry points."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from elife_graph_builder.config import Config
from elife_graph_builder.deep_verification import FinalDeterminationPipeline
from elife_graph_builder.graph.neo4j_importer import StreamingNeo4jImporter
from elife_graph_builder.models import EnhancedEvidenceSegment
from elife_graph_builder.retrievers import (
    BM25Retriever,
    EnhancedEvidenceRetriever,
    TypeAwareEnhancedRetriever,
)
from elife_graph_builder.verification import determination_for, effective_classification
from scripts.analyze_pipeline_stats import (
    print_report,
    summarize_contexts,
    write_report,
)

ParallelPipeline = import_module(
    "scripts.3_deep_verification_parallel"
).ParallelDeepVerificationPipeline

FIRST = {"category": "NOT_SUBSTANTIATE", "confidence": 0.79, "citation_type": "CONCEPTUAL"}
REVISED = {
    "determination": "CORRECTED",
    "category": "OVERSIMPLIFY",
    "confidence": 0.9,
    "justification": "The claim omits the condition in the source.",
    "recommendation": "NEEDS_REVIEW",
}
CONFIRMED = {**REVISED, "category": FIRST["category"], "determination": "CONFIRMED"}


def response(data, finish="stop"):
    content = json.dumps(data) if isinstance(data, dict) else data
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish)
    return SimpleNamespace(choices=[choice], usage=None)


def context(second_round=None):
    return {
        "context_text": "The effect was universal.",
        "classification": FIRST,
        "second_round": second_round,
    }


def edge(*contexts):
    return {
        "source_id": "11111",
        "target_id": "22222",
        "reference_id": "bib1",
        "contexts_json": json.dumps(contexts),
    }


@pytest.fixture(params=["serial", "parallel"])
def review(request, monkeypatch, tmp_path, sample_article_xml):
    """Run real selection, parsing, counting and retry code with local doubles."""
    monkeypatch.setattr(Config, "SAMPLES_DIR", tmp_path)
    monkeypatch.setattr(Config, "RAW_XML_DIR", tmp_path)
    (tmp_path / "elife-22222-v2.xml").write_text(sample_article_xml, encoding="utf-8")
    monkeypatch.setattr(Config, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(Config, "DEEPSEEK_API_KEY", "unused")
    client = MagicMock()
    monkeypatch.setattr("elife_graph_builder.llm.OpenAI", lambda **kwargs: client)
    retriever = MagicMock()
    evidence = EnhancedEvidenceSegment(
        section="Results",
        text="Only under condition A.",
        paragraph_context="Only under condition A.",
        similarity_score=0.9,
    )
    retriever.retrieve_with_abstract.return_value = ("An abstract", [evidence])
    retriever.assess_evidence_quality.return_value = {"quality_score": 0.7}
    for name in ("EnhancedEvidenceRetriever", "TypeAwareEnhancedRetriever"):
        monkeypatch.setattr(f"elife_graph_builder.retrievers.{name}", lambda **kwargs: retriever)

    graph = MagicMock()
    monkeypatch.setattr(
        "elife_graph_builder.deep_verification.StreamingNeo4jImporter", lambda **kwargs: graph
    )
    state = SimpleNamespace(
        graph=graph,
        edges=[],
        complete=None,
        conflict=False,
        retriever=retriever,
        generate=client.chat.completions.create,
    )

    def query(statement, **params):
        if "AS total" in statement:
            return SimpleNamespace(single=lambda: {"total": len(state.edges)})
        if "SET c.citation_contexts_json" not in statement:
            return state.edges
        match = next(row for row in state.edges if row["contexts_json"] == params["original"])
        if state.conflict:
            return SimpleNamespace(single=lambda: {"updated": 0})
        state.complete = params["complete"]
        match["contexts_json"] = params["contexts_json"]
        return SimpleNamespace(single=lambda: {"updated": 1})

    graph.driver.session.return_value.__enter__.return_value.run.side_effect = query
    if request.param == "parallel":
        state.pipeline = ParallelPipeline(max_context_workers=2, max_citation_workers=2)
        state.run = state.pipeline.run_parallel
    else:
        state.pipeline = FinalDeterminationPipeline()
        state.run = state.pipeline.run
    return state


@pytest.mark.parametrize(
    "bad_response",
    [
        pytest.param(response("{"), id="malformed-json"),
        pytest.param(TimeoutError("do not retain raw provider errors"), id="timeout"),
        pytest.param(
            response({k: v for k, v in CONFIRMED.items() if k != "determination"}),
            id="missing-determination",
        ),
    ],
)
def test_failure_then_retry_is_counted_once(review, bad_response, tmp_path, caplog):
    # A resolved edge and a resolved first context must not hide a later failure.
    review.edges = [edge(context(CONFIRMED)), edge(context(CONFIRMED), context())]
    review.generate.side_effect = [bad_response, response(REVISED)]
    initial = review.run(batch_size=1)
    assert initial["failed"] == initial["attempted"] == 1
    assert initial["confirmed"] == initial["corrected"] == initial["contexts_processed"] == 0
    assert review.complete is False
    saved = json.loads(review.edges[1]["contexts_json"])
    assert saved[0]["second_round"] == CONFIRMED
    assert saved[1]["classification"] == FIRST
    failed = saved[1]["second_round"]
    assert failed["determination"] == "FAILED"
    assert failed["category"] is failed["confidence"] is failed["recommendation"] is None
    assert failed["first_round_category"] == FIRST["category"]
    assert "do not retain raw" not in json.dumps(failed) + caplog.text
    assert effective_classification(saved[1]) == {}
    report = summarize_contexts([saved[1]])
    assert report["second_round_failed"] == report["second_round_attempted"] == 1
    assert report["determination_distribution"] == report["second_round_categories"] == {}
    assert report["recommendation_distribution"] == {}
    assert report["second_round_revision_rate"] is None

    retry = review.run(batch_size=1)
    assert retry["attempted"] == retry["corrected"] == retry["contexts_processed"] == 1
    assert retry["confirmed"] == retry["failed"] == 0
    assert review.complete is True
    resolved = json.loads(review.edges[1]["contexts_json"])[1]
    result = effective_classification(resolved)
    assert result["category"] == "OVERSIMPLIFY"
    assert len(result["failure_history"]) == 1
    assert result["failure_history"][0]["classified_at"] == failed["classified_at"]
    assert review.run(batch_size=1)["attempted"] == 0
    assert review.generate.call_count == 2

    output = tmp_path / "report.json"
    stats = write_report(review.graph, output)
    assert json.loads(output.read_text()) == stats
    assert stats["second_round_completed"] == stats["second_round_total"] == 3
    assert stats["second_round_failed"] == 0
    assert stats["second_round_previous_failures"] == 1
    assert stats["determination_distribution"] == {"CONFIRMED": 2, "CORRECTED": 1}
    assert stats["second_round_revision_rate"] == pytest.approx(1 / 3)
    assert "SUPPORT" not in stats["second_round_categories"]


@pytest.mark.parametrize(
    "invalid",
    [
        response({**CONFIRMED, "determination": "UNCERTAIN"}),
        response({**CONFIRMED, "category": "SUPPORT"}),
        response({**REVISED, "category": "UNKNOWN"}),
        response({**REVISED, "confidence": 1.1}),
        response({**REVISED, "confidence": None}),
        response({**REVISED, "confidence": True}),
        response({**REVISED, "recommendation": "UNKNOWN"}),
        response({**REVISED, "justification": " "}),
        response(CONFIRMED, finish="length"),
        response("[]"),
        response(None),
    ],
)
def test_invalid_responses_are_never_verdicts(review, invalid):
    review.edges = [edge(context())]
    review.generate.return_value = invalid
    assert review.run()["failed"] == 1
    assert not review.complete


def test_legacy_errors_and_insufficient_evidence_stay_eligible(review):
    legacy = {**CONFIRMED, "justification": "EVAL_FAILED: sensitive provider error"}
    assert determination_for(legacy) == "FAILED"
    assert effective_classification(context(legacy)) == {}
    assert effective_classification(context()) == FIRST
    review.edges = [edge(context(legacy))]
    review.generate.return_value = response(CONFIRMED)
    review.retriever.retrieve_with_abstract.side_effect = [
        ("", []),
        review.retriever.retrieve_with_abstract.return_value,
    ]

    skipped = review.run()
    assert skipped["skipped"] == 1
    assert skipped["attempted"] == 0
    assert review.complete is False
    review.generate.assert_not_called()

    assert review.run()["confirmed"] == 1
    assert review.complete is True
    assert "sensitive provider error" not in review.edges[0]["contexts_json"]
    report = summarize_contexts(json.loads(review.edges[0]["contexts_json"]))
    assert report["second_round_previous_failures"] == 1
    assert report["second_round_completed"] == 1


def test_partial_edge_retry_keeps_successes(review):
    review.edges = [edge(context(), context())]
    review.generate.side_effect = [response(CONFIRMED), TimeoutError(), response(REVISED)]
    initial = review.run()
    assert initial["confirmed"] == initial["failed"] == 1
    assert not review.complete
    retry = review.run()
    assert retry["corrected"] == 1
    assert retry["confirmed"] == retry["failed"] == 0
    assert review.complete
    assert review.generate.call_count == 3


def test_conflicting_write_does_not_count_unsaved_judgment(review):
    review.edges = [edge(context())]
    review.generate.return_value = response(CONFIRMED)
    review.conflict = True
    counts = review.run()
    assert counts["confirmed"] == counts["corrected"] == 0
    assert counts["failed"] == 1


def test_unreadable_edge_does_not_hide_other_contexts(review, tmp_path):
    review.edges = [{**edge(), "contexts_json": "broken"}, edge(context())]
    review.generate.return_value = response(CONFIRMED)
    assert review.run(batch_size=1)["confirmed"] == 1
    stats = write_report(review.graph, tmp_path / "report.json")
    assert stats["unreadable_edges"] == 1
    assert stats["second_round_completed"] == 1
    assert stats["second_round_failed"] == 0


@pytest.mark.parametrize("type_aware", [True, False])
def test_concurrent_retrieval_uses_separate_paper_indices(monkeypatch, type_aware):
    """Force the second paper to finish indexing before either paper is searched."""
    ready = Barrier(2, timeout=5)
    build = BM25Retriever.build_index_from_paragraphs

    def synchronized_build(index, paragraphs):
        count = build(index, paragraphs)
        ready.wait()
        return count

    monkeypatch.setattr(BM25Retriever, "build_index_from_paragraphs", synchronized_build)
    semantic = MagicMock()
    semantic.embed_batch.return_value = [[1]]
    semantic.compute_similarity.return_value = 0.8
    if type_aware:
        retriever = TypeAwareEnhancedRetriever(semantic=semantic)
        options = {"citation_type": "CONCEPTUAL"}
    else:
        monkeypatch.setattr(
            "elife_graph_builder.retrievers.enhanced_retriever.SemanticRetriever", lambda: semantic
        )
        retriever = EnhancedEvidenceRetriever()
        options = {}

    def retrieve(term):
        article = f"""
            <article><body><sec><title>Results</title>
            <p>The team measured {term} across all of the sites included in the comparison.</p>
            <p>The authors excluded sites where instruments were damaged.</p>
            <p>Weather conditions remained stable throughout the observation period.</p>
            </sec></body></article>
        """
        _, segments = retriever.retrieve_with_abstract(term, article, **options)
        assert len(segments) == 1
        assert term in segments[0].text
        assert segments[0].similarity_score == 0.8
        if type_aware:
            assert segments[0].ranking_score == pytest.approx(2.4)

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(retrieve, ("temperature", "humidity")))


def test_empty_graph_and_unresolved_checks_do_not_report_rates(capsys):
    stats = summarize_contexts([context(), context({"determination": "SKIPPED"}), context({})])
    assert (
        stats["second_round_pending"]
        == stats["second_round_skipped"]
        == stats["second_round_failed"]
        == 1
    )
    assert stats["second_round_total"] == 0
    print_report(
        {
            **summarize_contexts([]),
            "total_articles": 0,
            "total_citations": 0,
            "citing_articles": 0,
            "referenced_only_articles": 0,
            "qualified_citations": 0,
        }
    )
    output = capsys.readouterr().out
    assert "No completed" in output
    assert "revision rate" not in output


@pytest.mark.integration
def test_neo4j_persists_retry_history(review, monkeypatch, sample_article_xml):
    """Exercise the actual Cypher on a disposable graph with a stubbed model."""
    uri = os.getenv("CFS_TEST_NEO4J_URI")
    if not uri:
        pytest.skip("Set CFS_TEST_NEO4J_URI for disposable graph tests")

    graph = StreamingNeo4jImporter(uri, "neo4j", os.getenv("CFS_TEST_NEO4J_PASSWORD", "unused"))
    pipeline = review.pipeline
    pipeline.neo4j = graph
    monkeypatch.setattr(pipeline, "_get_article_xml", lambda _: sample_article_xml)
    review.generate.side_effect = [TimeoutError(), response(REVISED)]
    source, target = f"test-{uuid4()}", f"test-{uuid4()}"
    select = pipeline._get_suspicious_citations

    def only_this_edge(limit):
        return [row for row in select() if row["source_id"] == source][:limit]

    monkeypatch.setattr(pipeline, "_get_suspicious_citations", only_this_edge)
    try:
        with graph.driver.session() as db:
            db.run(
                """
                CREATE (s:Article {article_id: $source}), (t:Article {article_id: $target}),
                       (s)-[:CITES {qualified: true, classified: true, reference_id: 'bib1',
                                    citation_contexts_json: $contexts}]->(t)
            """,
                source=source,
                target=target,
                contexts=json.dumps([context(CONFIRMED), context()]),
            ).consume()
            try:
                check = """
                    MATCH (:Article {article_id: $source})-[c:CITES]->()
                    RETURN c.second_round_classified AS complete, c.citation_contexts_json AS contexts
                """
                assert review.run()["failed"] == 1
                assert db.run(check, source=source).single()["complete"] is False
                assert review.run()["corrected"] == 1
                assert review.run()["attempted"] == 0
                row = db.run(check, source=source).single()
                assert row["complete"] is True
                stats = summarize_contexts(json.loads(row["contexts"]))
                assert stats["second_round_previous_failures"] == 1
                assert stats["determination_distribution"] == {"CONFIRMED": 1, "CORRECTED": 1}
            finally:
                db.run(
                    "MATCH (a:Article) WHERE a.article_id IN $ids DETACH DELETE a",
                    ids=[source, target],
                ).consume()
    finally:
        graph.close()
