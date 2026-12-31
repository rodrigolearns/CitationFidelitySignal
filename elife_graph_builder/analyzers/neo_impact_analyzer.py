"""Workflow 5, grouped by reference instead of individual citation contexts."""

import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Literal

from lxml import etree
from pydantic import BaseModel, Field

from ..config import Config
from ..llm import completion_options, create_client
from ..parsers.jats_parser import JATSParser
from ..prompts.neo_phase_a_prompt import format_phase_a_prompt
from ..prompts.neo_phase_b_prompt import format_phase_b_prompt
from ..utils.xml_cache import cached_xml

logger = logging.getLogger(__name__)
Rating = Literal["CRITICAL_CONCERN", "MODERATE_CONCERN", "MINOR_CONCERN", "FALSE_ALARM"]


class ReferenceAssessment(BaseModel):
    color_rating: Rating
    impact_statement: str = Field(min_length=1)
    specific_issues: list[str]
    consequences: str
    sections_affected: list[str]
    pattern_analysis: dict[str, str] = Field(default_factory=dict)


class Synthesis(BaseModel):
    overall_classification: Rating
    accumulated_caveats: list[str]
    sections_with_issues: dict[str, list[str]]
    recommendations_for_reviewers: list[str]
    recommendations_for_readers: list[str]
    executive_summary: str = Field(min_length=1)


def parse_assessment(response: str, schema: type[BaseModel]) -> dict:
    """Accept bare or fenced JSON. Invalid results carry no scientific verdict."""
    if not isinstance(response, str):
        raise TypeError("No model response")
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", response, re.DOTALL | re.IGNORECASE)
    text = fenced.group(1) if fenced else response.strip()
    try:
        return schema.model_validate_json(text).model_dump()
    except ValueError:
        raise ValueError(f"Invalid {schema.__name__} response from provider") from None


def _paper(path: Path, article_id: str) -> tuple[dict, str]:
    """Use article metadata and prose, leaving raw XML and back matter out of prompts."""
    root = etree.parse(
        str(path), etree.XMLParser(resolve_entities=False, no_network=True)
    ).getroot()
    metadata = JATSParser().extract_metadata(root, path)
    if metadata.article_id.removeprefix("e").lstrip("0") != article_id.lstrip("0"):
        raise ValueError(f"Unexpected article ID in {path.name}")
    body = root.find("{*}body")
    if body is None or not "".join(body.itertext()).strip():
        raise ValueError(f"Missing article body in {path.name}")
    parts = [metadata.title]
    for node in [root.find(".//{*}article-meta/{*}abstract"), body]:
        if node is not None:
            parts.append(" ".join("".join(node.itertext()).split()))
    return {
        "title": metadata.title,
        "authors": metadata.authors,
        "article_id": metadata.article_id,
    }, "\n\n".join(parts)


class NeoImpactAnalyzer:
    """Analyze assessed mentions for each available reference, then synthesize."""

    def __init__(self, provider: str | None = None, model: str | None = None):
        self.provider, self.model, self.client = create_client(provider, model)

    def group_citations_by_reference(self, citing_paper_id: str, all_contexts: list[dict]) -> dict:
        grouped = defaultdict(lambda: {"suspicious": [], "supporting": [], "all_contexts": []})
        for context in all_contexts:
            label = context["classification"]
            if label in ("HIGH_CONCERN", "MODERATE_CONCERN", "MINOR_CONCERN"):
                group = "suspicious"
            elif label == "FALSE_ALARM":
                group = "supporting"
            else:
                continue
            reference = grouped[context["target_article_id"]]
            reference[group].append(context)
            reference["all_contexts"].append(context)
        return dict(grouped)

    def analyze_reference_usage(
        self,
        citing_paper_id: str,
        citing_paper_text: str,
        ref_paper_id: str,
        ref_paper_text: str,
        suspicious_contexts: list[dict],
        supporting_contexts: list[dict],
    ) -> dict:
        prompt = format_phase_a_prompt(
            citing_paper_text, ref_paper_text, suspicious_contexts, supporting_contexts
        )
        return {
            **parse_assessment(self._call_llm(prompt), ReferenceAssessment),
            "reference_paper_id": ref_paper_id,
            "suspicious_count": len(suspicious_contexts),
            "supporting_count": len(supporting_contexts),
        }

    def synthesize_cumulative_impact(
        self, citing_paper_id: str, citing_paper_metadata: dict, reference_analyses: list[dict]
    ) -> dict:
        if not reference_analyses:
            raise FileNotFoundError("No assessed references with XML in data/samples")
        prompt = format_phase_b_prompt(citing_paper_metadata, reference_analyses)
        return parse_assessment(self._call_llm(prompt), Synthesis)

    def run_neo_analysis(
        self, citing_paper_id: str, citing_paper_path: Path, all_contexts: list[dict]
    ) -> dict:
        metadata, citing_text = _paper(citing_paper_path, citing_paper_id)
        grouped = self.group_citations_by_reference(citing_paper_id, all_contexts)
        references = []
        skipped = []
        for ref_id, contexts in grouped.items():
            ref_path = cached_xml(Config.SAMPLES_DIR, ref_id)
            if not ref_path:
                logger.warning("Skipping missing XML for reference %s", ref_id)
                skipped.append(ref_id)
                continue
            _, ref_text = _paper(ref_path, ref_id)
            references.append(
                self.analyze_reference_usage(
                    citing_paper_id,
                    citing_text,
                    ref_id,
                    ref_text,
                    contexts["suspicious"],
                    contexts["supporting"],
                )
            )

        synthesis = self.synthesize_cumulative_impact(citing_paper_id, metadata, references)
        return {
            "citing_paper_id": citing_paper_id,
            "reference_analyses": references,
            "synthesis": synthesis,
            "metadata": {
                "provider": self.provider,
                "model": self.model,
                "skipped_references": skipped,
                "total_references_analyzed": len(references),
                "total_suspicious_citations": sum(ref["suspicious_count"] for ref in references),
                "total_supporting_citations": sum(ref["supporting_count"] for ref in references),
            },
        }

    def _call_llm(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            **completion_options(self.provider, self.model, max_tokens=8192, thinking=True),
        )
        return response.choices[0].message.content
