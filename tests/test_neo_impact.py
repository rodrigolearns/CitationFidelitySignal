"""Reference-centric workflow tests with an offline provider stand-in."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elife_graph_builder.analyzers.neo_impact_analyzer import NeoImpactAnalyzer
from elife_graph_builder.config import Config

REFERENCE = {
    "color_rating": "FALSE_ALARM",
    "impact_statement": "The wording is supported.",
    "specific_issues": [],
    "consequences": "No changes needed.",
    "sections_affected": [],
}
REPORT = {
    "overall_classification": "FALSE_ALARM",
    "executive_summary": "No issues found in this example.",
    "accumulated_caveats": [],
    "sections_with_issues": {},
    "recommendations_for_reviewers": [],
    "recommendations_for_readers": [],
}
CONTEXTS = [
    {"target_article_id": "11111", "classification": "HIGH_CONCERN"},
    {"target_article_id": "11111", "classification": "FALSE_ALARM"},
    {"target_article_id": "22222", "classification": "FAILED"},
    {"target_article_id": "33333", "classification": "MODERATE_CONCERN"},
]


def reply(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def analyzer(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "SAMPLES_DIR", tmp_path)
    monkeypatch.setattr(Config, "OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(Config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr("elife_graph_builder.llm.OpenAI", Mock())
    return NeoImpactAnalyzer()


@pytest.fixture
def reference(tmp_path, sample_article_xml):
    (tmp_path / "elife-11111-v2.xml").write_text(sample_article_xml.replace("12345", "11111"))


def test_reference_groups_and_missing_xml(analyzer, reference, sample_xml_path):
    create = analyzer.client.chat.completions.create
    create.side_effect = [
        reply("```json\n" + json.dumps(REFERENCE) + "\n```"),
        reply(json.dumps(REPORT)),
    ]
    analysis = analyzer.run_neo_analysis("12345", sample_xml_path, CONTEXTS)
    assert analysis["metadata"]["total_references_analyzed"] == 1
    assert analysis["metadata"]["total_suspicious_citations"] == 1
    assert analysis["metadata"]["total_supporting_citations"] == 1
    assert analysis["metadata"]["skipped_references"] == ["33333"]
    assert analysis["synthesis"] == REPORT
    assert create.call_count == 2
    first, second = [call.kwargs for call in create.call_args_list]
    assert "max_completion_tokens" in first
    assert "<article-meta>" not in first["messages"][0]["content"]
    assert "Test Article About Neural Circuits" in second["messages"][0]["content"]


def test_no_synthesis_without_references(analyzer, sample_xml_path):
    with pytest.raises(FileNotFoundError):
        analyzer.run_neo_analysis("12345", sample_xml_path, CONTEXTS)
    analyzer.client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize(
    "outputs",
    [
        ["invalid JSON"],
        ["{}"],
        [json.dumps({**REFERENCE, "color_rating": "unknown"})],
        [json.dumps(REFERENCE), "invalid JSON"],
        [json.dumps(REFERENCE), json.dumps({**REPORT, "overall_classification": None})],
    ],
)
def test_bad_output_cannot_become_a_paper_assessment(analyzer, reference, sample_xml_path, outputs):
    create = analyzer.client.chat.completions.create
    create.side_effect = [reply(output) for output in outputs]
    with pytest.raises(ValueError, match="response from provider"):
        analyzer.run_neo_analysis("12345", sample_xml_path, CONTEXTS)
    assert create.call_count == len(outputs)
