"""Opt-in integration test. Set CFS_TEST_NEO4J_URI to a disposable local graph."""

import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from neo4j import GraphDatabase

from web_interface.backend.main import Config, app


@pytest.mark.integration
def test_review_roundtrip(monkeypatch):
    uri = os.getenv("CFS_TEST_NEO4J_URI")
    if not uri:
        pytest.skip("Set CFS_TEST_NEO4J_URI for disposable graph tests")
    monkeypatch.setattr(Config, "NEO4J_URI", uri)
    monkeypatch.setattr(Config, "NEO4J_USER", "neo4j")
    monkeypatch.setattr(Config, "NEO4J_PASSWORD", os.getenv("CFS_TEST_NEO4J_PASSWORD", ""))
    monkeypatch.setattr(Config, "NEO4J_DATABASE", "neo4j")
    source, target = f"test-{uuid4()}", f"test-{uuid4()}"
    contexts = [
        {
            "instance_id": 1,
            "classification": {"category": "MISQUOTE"},
            "second_round": {
                "determination": "CONFIRMED",
                "category": "MISQUOTE",
                "justification": "EVAL_FAILED: provider unavailable",
            },
        },
        {
            "instance_id": 2,
            "classification": {"category": "CONTRADICT"},
            "second_round": {"determination": "CORRECTED", "category": "SUPPORT"},
        },
        {"instance_id": 3, "classification": {"category": "OVERSIMPLIFY"}},
        {"instance_id": 4, "classification": {"category": "CONTRADICT"}},
        {"instance_id": 5, "classification": None},
    ]
    with (
        GraphDatabase.driver(uri, auth=("neo4j", Config.NEO4J_PASSWORD)) as driver,
        driver.session(database="neo4j") as db,
        TestClient(app, base_url="http://localhost") as client,
    ):
        db.run(
            """
            CREATE (s:Article {article_id: $source, title: 'Source'}),
                   (t:Article {article_id: $target, title: 'Target'}),
                   (s)-[:CITES {qualified: true, reference_id: 'a', context_count: 5,
                                citation_contexts_json: $contexts, qualified_at: datetime()}]->(t),
                   (s)-[:CITES {qualified: true, reference_id: 'b', context_count: 1,
                                citation_contexts_json: '[{"instance_id":1}]'}]->(t)
        """,
            source=source,
            target=target,
            contexts=json.dumps(contexts),
        ).consume()
        try:
            assert client.get("/api/health").status_code == 200
            assert client.get("/api/stats").json()["total_contexts"] >= 6
            items = client.get("/api/citations").json()["citations"]
            item = next(i for i in items if i["source_id"] == source and i["reference_id"] == "a")
            assert item["second_round_summary"]["failed_count"] == 1
            url = f"/api/citations/{source}/{target}"
            assert client.get(url).status_code == 409
            assert client.put(f"{url}/review-status?reviewed=true").status_code == 409
            assert (
                client.put(f"{url}/review-status?reviewed=true&reference_id=a").status_code == 200
            )
            assert client.put(
                f"{url}/classification?instance_id=3&classification=SUPPORT&reference_id=a"
            ).is_success
            assert client.put(
                f"{url}/comment?instance_id=3&reference_id=a", json={"comment": "A & B"}
            ).is_success
            assert (
                client.put(
                    f"{url}/comment?instance_id=99&reference_id=a", json={"comment": "x"}
                ).status_code
                == 404
            )
            detail = client.get(f"{url}?reference_id=a").json()["contexts"]
            assert detail[0]["second_round"]["determination"] == "FAILED"
            assert all(c["classification"]["manually_reviewed"] for c in detail)
            assert detail[2]["classification"]["user_comment"] == "A & B"
            assert detail[2]["classification"]["user_classification"] == "SUPPORT"
            assert client.put(
                f"{url}/review?instance_id=3&reference_id=a",
                json={"classification": "MISQUOTE", "comment": "Review in context"},
            ).is_success
            detail = client.get(f"{url}?reference_id=a").json()["contexts"]
            assert detail[2]["classification"]["user_comment"] == "Review in context"
            assert detail[2]["classification"]["user_classification"] == "MISQUOTE"
            assert client.get(f"{url}?reference_id=b").json()["contexts"] == [{"instance_id": 1}]
            papers = client.get("/api/problematic-papers").json()
            assert next(p for p in papers if p["article_id"] == source)["problematic_count"] == 2
            paper_url = f"/api/problematic-paper/{source}"
            assert client.put(f"{paper_url}/neo-notes", json={"notes": "Check methods"}).is_success
            graph = app.state.graph
            assert graph.save_neo_impact_analysis(
                source, {"synthesis": {"overall_classification": "FALSE_ALARM"}}
            )
            assert graph.store_impact_analysis(source, {"overall_classification": "MINOR_CONCERN"})
            paper = client.get(paper_url).json()
            assert paper["neo_reviewer_notes"] == "Check methods"
            assert len(paper["problematic_citations"]) == 2
            grouped = graph.get_analysis_contexts(source)
            assert [c["classification"] for c in grouped] == [
                "FALSE_ALARM",
                "MODERATE_CONCERN",
                "HIGH_CONCERN",
            ]
            assert "A & B" not in str(grouped)
        finally:
            db.run(
                "MATCH (a:Article) WHERE a.article_id IN $ids DETACH DELETE a", ids=[source, target]
            ).consume()
