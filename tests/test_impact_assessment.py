"""Exercise both stages of classic paper analysis with synthetic graph and SDK replies."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from elife_graph_builder.config import Config
from elife_graph_builder.impact_assessment import ImpactAssessmentWorkflow

ASSESSMENT = {
    "citation_id": 1,
    "impact_assessment": "FALSE_POSITIVE",
    "citation_role": {"type": "BACKGROUND"},
    "citing_paper_claim": {"specific_claim": "The data extend a previous observation."},
    "reference_paper_evidence": {"summary": "The earlier study reported the same pattern."},
    "validity_impact": {"affects_main_finding": False, "explanation": "No conflict."},
}
REPORT = {
    "pattern_analysis": {},
    "overall_classification": "FALSE_ALARM",
    "executive_summary": "No evidence of a conflict in this example.",
    "detailed_report": "The cited paper supports this claim.",
    "recommendations": {
        "for_reviewers": "Check the example.",
        "for_readers": "Read both excerpts.",
    },
}


def reply(data):
    message = SimpleNamespace(content=json.dumps(data))
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def workflow(tmp_path, sample_article_xml, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "elife-12345-v4.xml").write_text(sample_article_xml)
    (tmp_path / "elife-11111-v2.xml").write_text(sample_article_xml.replace("12345", "11111"))
    monkeypatch.setattr(Config, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(Config, "DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setattr(Config, "DEEPSEEK_MODEL", "test-model")
    sdk = MagicMock()
    graph = MagicMock()
    monkeypatch.setattr("elife_graph_builder.llm.OpenAI", lambda **kwargs: sdk)
    monkeypatch.setattr(
        "elife_graph_builder.impact_assessment.StreamingNeo4jImporter", lambda *args: graph
    )
    first = {"category": "MISQUOTE", "confidence": 0.8, "user_comment": "private-review-note"}
    contexts = [
        {"instance_id": 1, "classification": first, "second_round": {"determination": "FAILED"}},
        {
            "instance_id": 2,
            "classification": first,
            "second_round": {
                "determination": "CORRECTED",
                "category": "OVERSIMPLIFY",
                "confidence": 0.7,
            },
        },
        {
            "instance_id": 3,
            "classification": first,
            "second_round": {"determination": "CORRECTED", "category": "SUPPORT"},
        },
        {
            "instance_id": 4,
            "classification": first,
            "second_round": {
                "determination": "CONFIRMED",
                "category": "MISQUOTE",
                "justification": "EVAL_FAILED: invalid JSON",
            },
        },
    ]
    graph.driver.session.return_value.__enter__.return_value.run.return_value = [
        {
            "target_id": "11111",
            "ref_id": "bib1",
            "contexts_json": json.dumps(contexts),
        }
    ]
    pipeline = ImpactAssessmentWorkflow(samples_dir=tmp_path)
    try:
        yield pipeline, sdk.chat.completions.create, graph.store_impact_analysis
    finally:
        pipeline.close()


def test_classic_impact_on_current_flagged_contexts_only(workflow):
    pipeline, create, store = workflow
    create.side_effect = [reply([ASSESSMENT]), reply(REPORT)]
    result = pipeline.analyze_paper("12345")
    assert result.total_citations_count == 4
    assert result.problematic_citations_count == 1
    assert result.citing_paper_metadata["title"] == "Test Article About Neural Circuits"
    assert result.model_used == "test-model/test-model"
    assert result.overall_classification == "FALSE_ALARM"
    first, second = [call.kwargs for call in create.call_args_list]
    assert "OVERSIMPLIFY" in first["messages"][-1]["content"]
    assert "Our findings confirm previous observations" in first["messages"][-1]["content"]
    assert "private-review-note" not in str(create.call_args_list)
    assert first["extra_body"]["thinking"]["type"] == "disabled"
    assert second["extra_body"]["thinking"]["type"] == "enabled"
    store.assert_called_once_with("12345", result.model_dump())


@pytest.mark.parametrize(
    "outputs",
    [
        [reply([])],
        [reply([ASSESSMENT, ASSESSMENT])],
        [reply([ASSESSMENT]), reply({**REPORT, "overall_classification": "UNKNOWN"})],
    ],
)
def test_incomplete_classic_analysis_never_saves_a_report(workflow, outputs):
    pipeline, create, store = workflow
    create.side_effect = outputs
    with pytest.raises(ValueError):
        pipeline.analyze_paper("12345")
    assert create.call_count == len(outputs)
    store.assert_not_called()
