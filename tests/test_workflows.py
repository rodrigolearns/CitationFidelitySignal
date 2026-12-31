"""Smoke tests that never need a graph, provider credentials or model weights."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from elife_graph_builder.data_ingestion.async_fetcher import AsyncELifeFetcher
from elife_graph_builder.graph_construction import StreamingCitationPipeline
from elife_graph_builder.utils.xml_cache import cached_xml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted((ROOT / "scripts").glob("[1-5]_*.py")) + [
    ROOT / "scripts/run_workflow5_parallel.py",
    ROOT / "scripts/neo_workflow5_test.py",
]


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_help_needs_no_setup(script, tmp_path):
    result = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=tmp_path,
        env={
            **os.environ,
            "OPENAI_API_KEY": "",
            "DEEPSEEK_API_KEY": "",
            "NEO4J_PASSWORD": "",
            "HF_HUB_OFFLINE": "1",
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()
    assert not list(tmp_path.iterdir())


def test_graph_build_limits_articles_and_resumes(monkeypatch, tmp_path, sample_xml_path):
    graph = MagicMock()
    graph.get_stats.return_value = {"articles": 3, "citations": 2}
    monkeypatch.setattr(
        "elife_graph_builder.graph_construction.StreamingNeo4jImporter", lambda: graph
    )
    monkeypatch.setattr("elife_graph_builder.graph_construction.time.sleep", lambda _: None)
    pipeline = StreamingCitationPipeline(tmp_path)
    pipeline.fetcher = MagicMock(last_api_page=4)
    pipeline.fetcher.download_sample_articles.return_value = [sample_xml_path]
    pipeline.run_continuous(total_articles=1, batch_size=50)
    assert pipeline.fetcher.download_sample_articles.call_args.args == (1,)
    edges = graph.import_edges_batch.call_args.args[0]
    assert [(edge.reference_id, edge.citation_count) for edge in edges] == [
        ("bib1", 2),
        ("bib2", 1),
    ]
    resumed = StreamingCitationPipeline(tmp_path)
    assert resumed.tracker.last_api_page == 4
    assert resumed.tracker.processed_ids == {"12345"}


def test_paginate_without_skipping_unprocessed_articles(tmp_path):
    fetcher = AsyncELifeFetcher(tmp_path)
    session = MagicMock()
    response = session.get.return_value.__aenter__.return_value
    response.status = 200
    response.raise_for_status = MagicMock()
    response.json = AsyncMock(
        return_value={
            "items": [
                {"id": "12345", "type": "research-article"},
                {"id": "22222", "type": "research-article"},
                {"id": "33333", "type": "research-article"},
            ]
        }
    )
    results = asyncio.run(
        fetcher.get_recent_articles_async(session, count=1, page=4, exclude={"12345"})
    )
    assert [article["id"] for article in results] == ["22222"]
    assert fetcher.last_api_page == 4
    assert session.get.call_args.kwargs["params"]["per-page"] == 100


def test_xml_fallback_skips_metadata_only_versions(monkeypatch, tmp_path, sample_article_xml):
    fetcher = AsyncELifeFetcher(tmp_path)
    monkeypatch.setattr(fetcher, "get_latest_version_async", AsyncMock(return_value=4))
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    session = MagicMock()
    response = session.get.return_value.__aenter__.return_value
    response.status = 200
    response.read = AsyncMock(side_effect=[b"<article/>", sample_article_xml.encode()])
    xml = asyncio.run(fetcher.download_article_xml_async(session, "12345", version=3))
    assert xml == tmp_path / "elife-12345-v3.xml"
    assert xml.read_text() == sample_article_xml
    assert not (tmp_path / "elife-12345-v4.xml").exists()
    latest = tmp_path / "elife-12345-v10.xml"
    latest.touch()
    assert cached_xml(tmp_path, "12345") == latest
    assert cached_xml(tmp_path, "../12345") is None
