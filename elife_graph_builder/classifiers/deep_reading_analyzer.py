"""Workflow 5 phase A. Assess each flagged citation against supplied excerpts."""

import json
import logging

from ..llm import completion_options, create_client
from ..models import CitationAssessment
from ..prompts.phase_a_citation_analysis_prompt import format_phase_a_prompt

logger = logging.getLogger(__name__)


class CitationAnalyzer:
    def __init__(self, model=None, temperature=0.1, use_caching=True, provider=None):
        self.provider, self.model, self.client = create_client(provider, model)
        self.temperature = temperature
        # Retain this argument for callers. Prompt caching is provider-managed.
        self.use_caching = use_caching
        self.max_context_tokens = 100_000

    def analyze(self, citing_paper, problematic_citations, reference_papers):
        """Keep batches small enough to fit both the excerpts and the response."""
        if not problematic_citations:
            raise ValueError("No citations to assess")
        assessments = []
        for offset in range(0, len(problematic_citations), 3):
            batch = problematic_citations[offset : offset + 3]
            system, user = format_phase_a_prompt(citing_paper, batch, reference_papers)
            if (len(system) + len(user)) // 4 > self.max_context_tokens:
                raise ValueError("Citation batch exceeds the estimated input budget")
            results = self._parse_response(self._call_llm(system, user))
            # The prompt numbers each batch starting at one. Reject partial,
            # duplicated or mismatched assessments before synthesis.
            results.sort(key=lambda result: result.citation_id)
            if [r.citation_id for r in results] != list(range(1, len(batch) + 1)):
                raise ValueError("The provider did not assess each citation exactly once")
            for result in results:
                result.citation_id += offset
            assessments.extend(results)
        return assessments

    def _call_llm(self, system_prompt, user_prompt):
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            **completion_options(
                self.provider, self.model, max_tokens=16384, temperature=self.temperature
            ),
        )
        return response.choices[0].message.content

    @staticmethod
    def _parse_response(response_text: str) -> list[CitationAssessment]:
        # A further model call to "repair" truncated records can invent evidence.
        if not response_text:
            raise ValueError("Empty impact assessment")
        text = response_text.strip()
        if text.startswith("```") and text.endswith("```"):
            text = text.partition("\n")[2][:-3].strip()
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("citations")
        if not isinstance(data, list) or not data:
            raise ValueError("Expected a non-empty list of citation assessments")
        assessments = [CitationAssessment.model_validate(item) for item in data]
        if any(
            assessment.impact_assessment
            not in {"HIGH_IMPACT", "MODERATE_IMPACT", "LOW_IMPACT", "FALSE_POSITIVE"}
            for assessment in assessments
        ):
            raise ValueError("Unrecognized citation impact")
        return assessments

    def analyze_batch(self, papers_data):
        """Analyze independent papers and return empty results for failed papers."""
        results = {}
        for data in papers_data:
            article_id = data["citing_paper"]["article_id"]
            try:
                results[article_id] = self.analyze(
                    data["citing_paper"], data["problematic_citations"], data["reference_papers"]
                )
            except Exception as exc:
                logger.error("Analysis failed for %s (%s)", article_id, type(exc).__name__)
                results[article_id] = []
        return results
