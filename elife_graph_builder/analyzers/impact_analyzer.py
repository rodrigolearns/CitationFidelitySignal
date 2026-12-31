"""Workflow 5 phase B. Synthesize the complete set of citation assessments."""

import logging

from ..llm import completion_options, create_client
from ..models import CombinedImpactAnalysis
from ..prompts.phase_b_synthesis_prompt import format_phase_b_prompt

logger = logging.getLogger(__name__)


class ImpactSynthesizer:
    def __init__(self, model=None, temperature=0.1, use_batch_api=False, provider=None):
        self.provider, self.model, self.client = create_client(provider, model)
        self.temperature = temperature
        # The original caller accepted this flag, but always used synchronous calls.
        if use_batch_api:
            logger.warning("Batch API unavailable. Using synchronous synthesis.")

    def generate_complete_analysis(
        self, paper_metadata, phase_a_assessments, problematic_citations_contexts
    ) -> CombinedImpactAnalysis:
        if not phase_a_assessments or len(phase_a_assessments) != len(
            problematic_citations_contexts
        ):
            raise ValueError("Synthesis requires an assessment for each flagged context")
        system, user = format_phase_b_prompt(
            paper_metadata, phase_a_assessments, problematic_citations_contexts
        )
        return self._parse_response(self._call_llm_sync(system, user))

    def _call_llm_sync(self, system_prompt, user_prompt):
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            **completion_options(
                self.provider,
                self.model,
                max_tokens=8192,
                thinking=True,
                temperature=self.temperature,
            ),
        )
        return response.choices[0].message.content

    @staticmethod
    def _parse_response(response_text: str) -> CombinedImpactAnalysis:
        if not response_text:
            raise ValueError("Empty synthesis")
        text = response_text.strip()
        if text.startswith("```") and text.endswith("```"):
            text = text.partition("\n")[2][:-3].strip()
        report = CombinedImpactAnalysis.model_validate_json(text)
        if report.overall_classification not in {
            "CRITICAL_CONCERN",
            "MODERATE_CONCERN",
            "MINOR_CONCERN",
            "FALSE_ALARM",
        }:
            raise ValueError("Unrecognized impact assessment")
        return report

    def analyze_batch_papers(self, papers_data):
        """Return reports for papers that completed both analysis phases."""
        results = {}
        for data in papers_data:
            article_id = data["paper_metadata"]["article_id"]
            try:
                results[article_id] = self.generate_complete_analysis(
                    data["paper_metadata"],
                    data["phase_a_assessments"],
                    data["problematic_citations"],
                )
            except Exception as exc:
                logger.error("Synthesis failed for %s (%s)", article_id, type(exc).__name__)
        return results
