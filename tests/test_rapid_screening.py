"""First-pass model contracts and retry semantics shared by both entry points."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from elife_graph_builder.classifiers import LLMClassifier
from elife_graph_builder.config import Config
from elife_graph_builder.rapid_screening import (
    CitationClassificationPipeline,
    ParallelClassificationPipeline,
)

LABEL = {
    "classification": "SUPPORT",
    "confidence": 0.8,
    "justification": "The example retains the qualification.",
    "citation_type": "CONCEPTUAL",
}


def response(data):
    message = SimpleNamespace(content=json.dumps(data))
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


@pytest.fixture
def provider(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr("elife_graph_builder.llm.OpenAI", client)
    monkeypatch.setattr(Config, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(Config, "DEEPSEEK_API_KEY", "example")
    return client


def test_openai_configures_its_client_explicitly(provider):
    classifier = LLMClassifier(api_key="example", provider="openai", model="test-model")
    assert classifier.model == "test-model"
    provider.assert_called_once_with(api_key="example")
    assert classifier.client is provider.return_value
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        LLMClassifier(api_key="example", provider="typo")


@pytest.mark.parametrize(
    "pipeline_class", [CitationClassificationPipeline, ParallelClassificationPipeline]
)
def test_failure_retains_evidence_and_retry_skips_completed_contexts(
    monkeypatch, provider, pipeline_class
):
    graph = MagicMock()
    run = graph.driver.session.return_value.__enter__.return_value.run
    run.return_value.single.return_value = {"updated": 1}
    monkeypatch.setattr(
        "elife_graph_builder.rapid_screening.StreamingNeo4jImporter", lambda *args: graph
    )
    create = provider.return_value.chat.completions.create
    create.side_effect = [TimeoutError("secret detail"), response(LABEL)]
    pipeline = pipeline_class()
    evidence = [{"section": "Results", "text": "Short example.", "similarity_score": 0.8}]
    pending = {
        "instance_id": 1,
        "section": "Introduction",
        "context_text": "The claim.",
        "evidence_segments": evidence,
        "classification": {"user_comment": "Recheck."},
    }
    complete = {**pending, "instance_id": 2, "classification": {"category": "SUPPORT"}}
    edge = {
        "source_id": "12345",
        "target_id": "11111",
        "ref_id": "bib1",
        "contexts_json": json.dumps([pending, complete]),
    }
    assert pipeline.classify_citation(edge)["failed"] == 1
    assert run.call_args.kwargs["complete"] is False
    assert run.call_args.kwargs["ref_id"] == "bib1"
    edge["contexts_json"] = run.call_args.kwargs["contexts_json"]
    assert "secret detail" not in edge["contexts_json"]
    first, second = json.loads(edge["contexts_json"])
    assert first["evidence_segments"] == evidence
    assert first["classification"]["category"] == "EVAL_FAILED"
    assert second == complete
    assert pipeline.classify_citation(edge)["processed"] == 1
    assert run.call_args.kwargs["complete"] is True
    first, second = json.loads(run.call_args.kwargs["contexts_json"])
    assert first["classification"]["category"] == "SUPPORT"
    assert first["classification"]["user_comment"] == "Recheck."
    assert second == complete
    assert create.call_count == 2
    assert create.call_args.kwargs["extra_body"]["thinking"]["type"] == "disabled"
