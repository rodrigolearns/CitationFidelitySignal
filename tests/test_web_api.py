"""API contracts without a running database, external network or provider."""

import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from web_interface.backend import main
from web_interface.backend.neo4j_client import (
    Neo4jClient,
    _citation,
    _public_context,
    _summary,
)


@pytest.fixture
def api(monkeypatch):
    graph = Mock(spec=Neo4jClient)
    monkeypatch.setattr(main, "Neo4jClient", lambda: graph)
    with TestClient(main.app, base_url="http://127.0.0.1") as client:
        yield client, graph
    graph.close.assert_called_once()


def test_health_checks_graph_without_exposing_provider_key(api, monkeypatch):
    client, graph = api
    monkeypatch.setattr(main.Config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(main.Config, "OPENAI_API_KEY", "sensitive")
    assert client.get("/api/health").json() == {
        "status": "ok",
        "provider": "openai",
        "provider_configured": True,
    }
    graph.check_connection.side_effect = ServiceUnavailable("sensitive")
    response = client.get("/api/health")
    assert response.status_code == 503
    assert "sensitive" not in response.text


@pytest.mark.parametrize("operation", ["analyze", "neo-analyze"])
def test_billable_requests_require_confirmation_and_a_key(api, monkeypatch, operation):
    client, graph = api
    monkeypatch.setattr(main.Config, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(main.Config, "DEEPSEEK_API_KEY", None)
    url = f"/api/problematic-paper/12345/{operation}"
    assert client.post(url).status_code == 403
    headers = {"X-Confirm-Provider-Use": "true"}
    assert client.post(url, headers=headers).status_code == 503
    assert client.post(url.replace("12345", "x"), headers=headers).status_code == 422
    assert not graph.method_calls


def test_cors_preflight(api):
    client, _ = api
    headers = {
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-Confirm-Provider-Use",
    }
    url = "/api/problematic-paper/12345/analyze"
    assert client.options(url, headers=headers).status_code == 200
    headers["Origin"] = "https://example.org"
    assert client.options(url, headers=headers).status_code == 400


def test_missing_reviews_are_not_silent_successes_or_server_errors(api):
    client, graph = api
    graph.update_user_comment.return_value = False
    graph.update_neo_reviewer_notes.return_value = False
    url = "/api/citations/100/101/comment?instance_id=2&reference_id=bib1"
    assert client.put(url, json={"comment": "Review this"}).status_code == 404
    graph.update_user_comment.assert_called_once_with("100", "101", 2, "Review this", "bib1")
    assert client.put("/api/problematic-paper/100/neo-notes", json={"notes": ""}).status_code == 404
    assert client.put("/api/problematic-paper/100/neo-notes", json={}).status_code == 422


@pytest.mark.parametrize(
    "check",
    [
        {
            "determination": "CONFIRMED",
            "category": "MISQUOTE",
            "justification": "EVAL_FAILED: sensitive",
        },
        {"determination": "FAILED", "failure_history": [{"reason": "timeout"}]},
        {"category": "MISQUOTE"},
        "malformed",
    ],
)
def test_unresolved_checks_have_no_verdict(check):
    context = {"classification": {"category": "MISQUOTE"}, "second_round": check}
    row = _citation({"contexts_json": json.dumps([context])})
    assert row["classification"] == "MISQUOTE"
    assert row["second_round_determination"] == "FAILED"
    assert row["second_round_classification"] is None
    summary = row["second_round_summary"]
    assert summary["failed_count"] == 1
    assert (
        summary["contexts_with_second_round"]
        == summary["confirmed_count"]
        == summary["corrected_count"]
        == 0
    )
    public = _public_context(context)["second_round"]
    assert public["determination"] == "FAILED"
    assert public["category"] is public["recommendation"] is public["confidence"] is None
    assert "sensitive" not in str(public)
    assert context["second_round"] == check


def test_mixed_statuses_and_retry_count_only_current_successes():
    contexts = [
        {"second_round": {"determination": "SKIPPED"}},
        {"second_round": {"determination": "FAILED"}},
        {
            "second_round": {
                "determination": "CORRECTED",
                "category": "SUPPORT",
                "recommendation": "ACCURATE",
                "failure_history": [{"reason": "timeout"}],
            }
        },
        {
            "second_round": {
                "determination": "CONFIRMED",
                "category": "CONTRADICT",
                "recommendation": "NEEDS_REVIEW",
            }
        },
    ]
    summary = _summary(contexts)
    assert summary["failed_count"] == summary["skipped_count"] == 1
    assert summary["corrected_count"] == summary["confirmed_count"] == 1
    assert summary["contexts_with_second_round"] == 2
    assert summary["worst_category"] == "CONTRADICT"
    assert _public_context(contexts[2])["second_round"]["failure_history"] == [
        {"reason": "timeout"}
    ]


def test_unreadable_edge_does_not_hide_other_rows():
    assert "data_error" in _citation({"contexts_json": "broken"})
    assert _citation({"contexts_json": None})["second_round_summary"] is None


def test_reference_analysis_provider_error_is_private(api, monkeypatch, tmp_path):
    client, graph = api
    graph.get_analysis_contexts.return_value = [
        {"target_article_id": "11111", "classification": "HIGH_CONCERN"}
    ]
    monkeypatch.setattr(main.Config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(main.Config, "OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(main.Config, "SAMPLES_DIR", tmp_path)
    (tmp_path / "elife-12345-v8.xml").write_text("<article/>")
    analyzer = Mock()
    analyzer.run_neo_analysis.side_effect = ValueError("secret")
    monkeypatch.setattr(
        "elife_graph_builder.analyzers.neo_impact_analyzer.NeoImpactAnalyzer", lambda: analyzer
    )
    response = client.post(
        "/api/problematic-paper/12345/neo-analyze", headers={"X-Confirm-Provider-Use": "true"}
    )
    assert response.status_code == 502
    assert "secret" not in response.text
    analyzer.client.close.assert_called_once()
    graph.save_neo_impact_analysis.assert_not_called()


def test_classic_analysis_closes_pipeline(api, monkeypatch, tmp_path):
    client, graph = api
    graph.get_problematic_paper_detail.return_value = {"problematic_citations": [{}]}
    monkeypatch.setattr(main.Config, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(main.Config, "DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setattr(main.Config, "SAMPLES_DIR", tmp_path)
    (tmp_path / "elife-12345-v8.xml").write_text("<article/>")
    pipeline = Mock()
    pipeline.analyze_paper.return_value.model_dump.return_value = {
        "overall_classification": "FALSE_ALARM"
    }
    monkeypatch.setattr(
        "elife_graph_builder.impact_assessment.ImpactAssessmentWorkflow",
        Mock(return_value=pipeline),
    )
    response = client.post(
        "/api/problematic-paper/12345/analyze", headers={"X-Confirm-Provider-Use": "true"}
    )
    assert response.json()["classification"] == "FALSE_ALARM"
    pipeline.close.assert_called_once()


def test_review_saves_both_fields_for_one_context(api):
    client, graph = api
    url = "/api/citations/100/101/review?instance_id=2&reference_id=bib1"
    assert client.put(url, json={"classification": "SUPPORT"}).status_code == 422
    body = {"classification": "SUPPORT", "comment": "Check sample size"}
    assert client.put(url, json=body).is_success
    graph.save_review.assert_called_once_with("100", "101", 2, "SUPPORT", "Check sample size", "bib1")
