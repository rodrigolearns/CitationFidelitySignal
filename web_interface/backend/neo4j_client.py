"""Queries and review operations for the local citation graph."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime

from neo4j import GraphDatabase

from elife_graph_builder.config import Config
from elife_graph_builder.verification import (
    COMPLETED,
    IMPACT_CATEGORIES,
    determination_for,
    effective_classification,
    parse_contexts,
)

PRIORITY = {"MISREPRESENTATION": 3, "NEEDS_REVIEW": 2, "ACCURATE": 1}


class ReviewConflict(Exception):
    """The selected reference or stored version is ambiguous."""


class InvalidContexts(Exception):
    """The saved citation data cannot be read safely."""


def _contexts(raw: str | None) -> list[dict]:
    if raw is None:
        return []
    contexts = parse_contexts(raw)
    if contexts is None:
        raise InvalidContexts
    return contexts


def _public_context(context: dict) -> dict:
    """Redact historical provider errors and remove their copied verdicts on read only."""
    saved = context.get("second_round")
    outcome = determination_for(saved)
    if outcome is None or outcome in COMPLETED:
        return context

    saved = saved if isinstance(saved, dict) else {}
    message = "Check failed" if outcome == "FAILED" else "Check skipped"
    return {
        **context,
        "second_round": {
            "determination": outcome,
            "category": None,
            "confidence": None,
            "recommendation": None,
            "justification": message,
            "user_overview": message,
            "failure_history": saved.get("failure_history", []),
            "classified_at": saved.get("classified_at"),
            "enhanced_evidence": saved.get("enhanced_evidence", []),
        },
    }


def _summary(contexts: list[dict]) -> dict | None:
    outcomes = Counter(determination_for(c.get("second_round")) for c in contexts)
    if outcomes[None] == len(contexts):
        return None

    completed = []
    for context in contexts:
        check = context.get("second_round")
        if determination_for(check) in COMPLETED:
            completed.append(
                {
                    "instance_id": context.get("instance_id"),
                    "section": context.get("section"),
                    **{
                        k: check.get(k)
                        for k in (
                            "category",
                            "recommendation",
                            "determination",
                            "confidence",
                            "user_overview",
                        )
                    },
                }
            )

    def priority(item):
        confidence = item["confidence"]
        return (
            PRIORITY.get(item["recommendation"], 0),
            -confidence if isinstance(confidence, (int, float)) else 0,
        )

    worst = max(completed, key=priority, default={})
    recommendations = Counter(c["recommendation"] for c in completed)
    return {
        "has_second_round": bool(completed),
        "total_contexts": len(contexts),
        "contexts_with_second_round": len(completed),
        "worst_recommendation": worst.get("recommendation"),
        "worst_category": worst.get("category"),
        "worst_instance_id": worst.get("instance_id"),
        "worst_section": worst.get("section"),
        "worst_user_overview": worst.get("user_overview"),
        "worst_confidence": worst.get("confidence"),
        "accurate_count": recommendations["ACCURATE"],
        "needs_review_count": recommendations["NEEDS_REVIEW"],
        "misrepresentation_count": recommendations["MISREPRESENTATION"],
        "confirmed_count": outcomes["CONFIRMED"],
        "corrected_count": outcomes["CORRECTED"],
        "failed_count": outcomes["FAILED"],
        "skipped_count": outcomes["SKIPPED"],
        "all_second_round": completed,
    }


def _citation(record) -> dict:
    citation = dict(record)
    raw = citation.pop("contexts_json")
    try:
        contexts = _contexts(raw)
    except InvalidContexts:
        contexts = []
        citation["data_error"] = "Could not read the stored citation contexts."

    first = (contexts[0].get("classification") or {}) if contexts else {}
    category = first.get("category") if isinstance(first, dict) else None
    if not category and contexts and not any(c.get("evidence_segments") for c in contexts):
        category = "INCOMPLETE_REFERENCE_DATA"

    summary = _summary(contexts)
    outcome = None
    if summary:
        # Keep the original aggregate convention, but never invent confirmation.
        for value in ("CORRECTED", "CONFIRMED", "FAILED", "SKIPPED"):
            if summary[value.lower() + "_count"]:
                outcome = value
                break

    return {
        **citation,
        "classified": bool(citation.get("classified")),
        "classification": category,
        "manually_reviewed": bool(contexts)
        and all(
            isinstance(c.get("classification"), dict)
            and c["classification"].get("manually_reviewed")
            for c in contexts
        ),
        "second_round_classification": summary and summary["worst_category"],
        "second_round_determination": outcome,
        "second_round_recommendation": summary and summary["worst_recommendation"],
        "second_round_summary": summary,
    }


# A paper can have several bibliography entries for the same source. Never
# update all of them when a client omits the optional reference ID.
_REFERENCE = """
    MATCH (source:Article {article_id: $source_id})-[c:CITES]->(target:Article {article_id: $target_id})
    WHERE c.qualified = true AND ($reference_id IS NULL OR c.reference_id = $reference_id)
"""


def _unique_reference(result):
    rows = list(result)
    if len(rows) > 1:
        raise ReviewConflict("Several references match. Select a reference_id.")
    return rows[0] if rows else None


class Neo4jClient:
    """Use the same graph as the research workflows."""

    def __init__(self, uri=None, user=None, password=None, database=None):
        self.database = database or Config.NEO4J_DATABASE
        self.driver = GraphDatabase.driver(
            uri or Config.NEO4J_URI,
            auth=(
                user or Config.NEO4J_USER,
                Config.NEO4J_PASSWORD if password is None else password,
            ),
            connection_timeout=5,
        )

    def close(self):
        self.driver.close()

    def check_connection(self):
        with self.driver.session(database=self.database) as session:
            session.run("RETURN 1").consume()

    def get_stats(self) -> dict:
        with self.driver.session(database=self.database) as session:
            return dict(
                session.run("""
                MATCH ()-[c:CITES]->() WHERE c.qualified = true
                RETURN count(c) AS qualified_citations,
                       sum(c.context_count) AS total_contexts,
                       count(CASE WHEN c.classified = true THEN 1 END) AS classified_citations
            """).single()
            )

    def get_qualified_citations(self) -> list[dict]:
        with self.driver.session(database=self.database) as session:
            records = session.run("""
                MATCH (source:Article)-[c:CITES]->(target:Article)
                WHERE c.qualified = true
                RETURN source.article_id AS source_id, source.doi AS source_doi,
                       source.title AS source_title, source.pub_year AS source_year,
                       source.authors AS source_authors,
                       target.article_id AS target_id, target.doi AS target_doi,
                       target.title AS target_title, target.pub_year AS target_year,
                       target.authors AS target_authors,
                       c.reference_id AS reference_id, c.context_count AS context_count,
                       toString(c.qualified_at) AS qualified_at, c.classified AS classified,
                       c.citation_contexts_json AS contexts_json
                ORDER BY c.qualified_at DESC, source_id, target_id, reference_id
            """)
            return [_citation(row) for row in records]

    def get_citation_detail(self, source_id, target_id, reference_id=None) -> dict | None:
        with self.driver.session(database=self.database) as session:
            record = _unique_reference(
                session.run(
                    _REFERENCE
                    + """
                RETURN source {id: source.article_id, .doi, .title, .authors, year: source.pub_year,
                               date: coalesce(toString(source.pub_date), toString(source.pub_year))} AS source,
                       target {id: target.article_id, .doi, .title, .authors, year: target.pub_year,
                               date: coalesce(toString(target.pub_date), toString(target.pub_year))} AS target,
                       c.reference_id AS reference_id, c.context_count AS context_count,
                       c.citation_contexts_json AS contexts_json, toString(c.qualified_at) AS qualified_at
                LIMIT 2
            """,
                    source_id=source_id,
                    target_id=target_id,
                    reference_id=reference_id,
                )
            )
            if not record:
                return None
            detail = dict(record)
            contexts = _contexts(detail.pop("contexts_json"))
            detail["contexts"] = [_public_context(c) for c in contexts]
            detail["second_round_summary"] = _summary(contexts)
            return detail

    def _update_review(self, source_id, target_id, reference_id, instance_id, **fields):
        def update(tx):
            row = _unique_reference(
                tx.run(
                    _REFERENCE
                    + """
                RETURN elementId(c) AS edge_id, c.citation_contexts_json AS original LIMIT 2
            """,
                    source_id=source_id,
                    target_id=target_id,
                    reference_id=reference_id,
                )
            )
            if not row:
                return False
            contexts = _contexts(row["original"])
            selected = [
                c for c in contexts if instance_id is None or c.get("instance_id") == instance_id
            ]
            if not selected:
                return False
            if instance_id is not None and len(selected) != 1:
                raise ReviewConflict("Several contexts share this instance ID.")
            for context in selected:
                classification = context.get("classification")
                if classification is None:
                    classification = context["classification"] = {}
                if not isinstance(classification, dict):
                    raise InvalidContexts
                classification.update(fields)

            # The SET expression depends directly on the property it updates.
            # Neo4j locks it before evaluating the comparison, avoiding lost edits.
            result = tx.run(
                """
                MATCH ()-[c:CITES]->() WHERE elementId(c) = $edge_id
                SET c.citation_contexts_json = CASE WHEN c.citation_contexts_json = $original
                    THEN $updated ELSE c.citation_contexts_json END
                RETURN c.citation_contexts_json = $updated AS saved
            """,
                edge_id=row["edge_id"],
                original=row["original"],
                updated=json.dumps(contexts),
            ).single()
            if not result or not result["saved"]:
                raise ReviewConflict("The citation changed. Reload it before saving.")
            return True

        with self.driver.session(database=self.database) as session:
            return session.execute_write(update)

    def update_review_status(self, source_id, target_id, reviewed, reference_id=None):
        return self._update_review(
            source_id, target_id, reference_id, None, manually_reviewed=reviewed
        )

    def update_user_classification(
        self, source_id, target_id, instance_id, user_classification, reference_id=None
    ):
        return self._update_review(
            source_id,
            target_id,
            reference_id,
            instance_id,
            user_classification=user_classification,
        )

    def save_review(self, source_id, target_id, instance_id, classification, comment, reference_id=None):
        """Apply the two fields of a manual review in the same graph transaction."""
        return self._update_review(
            source_id, target_id, reference_id, instance_id,
            user_classification=classification, user_comment=comment,
        )

    def update_user_comment(self, source_id, target_id, instance_id, comment, reference_id=None):
        return self._update_review(
            source_id, target_id, reference_id, instance_id, user_comment=comment
        )

    def get_problematic_papers(self) -> list[dict]:
        """Papers with at least two flagged contexts, using the latest valid labels."""
        papers = {}
        with self.driver.session(database=self.database) as session:
            records = session.run("""
                MATCH (source:Article)-[c:CITES]->(:Article)
                WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
                RETURN source.article_id AS article_id, source.title AS title, source.doi AS doi,
                       source.authors AS authors, source.impact_classification AS impact_classification,
                       c.citation_contexts_json AS contexts_json
            """)
            for record in records:
                try:
                    contexts = _contexts(record["contexts_json"])
                except InvalidContexts:
                    # An unreadable edge is still surfaced in the citation list.
                    continue
                count = sum(
                    effective_classification(c).get("category") in IMPACT_CATEGORIES
                    for c in contexts
                )
                if count:
                    paper = papers.setdefault(
                        record["article_id"],
                        {
                            "article_id": record["article_id"],
                            "title": record["title"],
                            "doi": record["doi"],
                            "authors": (record["authors"] or [])[:3],
                            "problematic_count": 0,
                            "impact_assessment": record["impact_classification"] or "NOT_PERFORMED",
                        },
                    )
                    paper["problematic_count"] += count
        severity = {
            "CRITICAL_CONCERN": 0,
            "MODERATE_CONCERN": 1,
            "MINOR_CONCERN": 2,
            "FALSE_ALARM": 3,
        }
        return sorted(
            (paper for paper in papers.values() if paper["problematic_count"] >= 2),
            key=lambda p: (
                severity.get(p["impact_assessment"], 4),
                -p["problematic_count"],
                p["article_id"],
            ),
        )

    def _paper_contexts(self, article_id):
        with self.driver.session(database=self.database) as session:
            records = session.run(
                """
                MATCH (:Article {article_id: $article_id})-[c:CITES]->(target:Article)
                WHERE c.qualified = true
                RETURN target.article_id AS target_id, target.title AS target_title,
                       target.doi AS target_doi, target.authors AS target_authors,
                       target.pub_year AS target_year, c.reference_id AS reference_id,
                       c.citation_contexts_json AS contexts_json
                ORDER BY target_id, reference_id
            """,
                article_id=article_id,
            )
            for record in records:
                target = dict(record)
                for context in _contexts(target.pop("contexts_json")):
                    yield target, context, effective_classification(context)

    def get_problematic_paper_detail(self, article_id: str) -> dict | None:
        with self.driver.session(database=self.database) as session:
            record = session.run(
                """
                MATCH (a:Article {article_id: $article_id})
                RETURN a.article_id AS article_id, a.title AS title, a.doi AS doi,
                       coalesce(a.authors, []) AS authors, a.pub_year AS pub_year,
                       a.impact_analysis_json AS impact_analysis,
                       a.impact_classification AS impact_classification,
                       toString(a.analyzed_at) AS analyzed_at,
                       a.neo_impact_analysis_json AS neo_impact_analysis,
                       a.neo_impact_classification AS neo_impact_classification,
                       toString(a.neo_analyzed_at) AS neo_analyzed_at,
                       coalesce(a.neo_reviewer_notes, '') AS neo_reviewer_notes
            """,
                article_id=article_id,
            ).single()
        if not record:
            return None
        paper = dict(record)
        for key in ("impact_analysis", "neo_impact_analysis"):
            if paper[key]:
                paper[key] = json.loads(paper[key])
        paper["problematic_citations"] = [
            {
                **target,
                "instance_id": context.get("instance_id"),
                "classification": assessment["category"],
                "context": context.get("context_text", ""),
                "justification": assessment.get("justification", ""),
                "second_round": context.get("second_round") or {},
            }
            for target, context, assessment in self._paper_contexts(article_id)
            if assessment.get("category") in IMPACT_CATEGORIES
        ]
        return paper

    def get_analysis_contexts(self, article_id: str) -> list[dict]:
        """Format assessed contexts for the reference-centric workflow, omitting reviewer notes."""
        levels = {
            "CONTRADICT": "HIGH_CONCERN",
            "MISQUOTE": "HIGH_CONCERN",
            "NOT_SUBSTANTIATE": "MODERATE_CONCERN",
            "OVERSIMPLIFY": "MODERATE_CONCERN",
            "IRRELEVANT": "MINOR_CONCERN",
            "SUPPORT": "FALSE_ALARM",
            "LEGITIMATE": "FALSE_ALARM",
        }
        contexts = []
        for target, context, assessment in self._paper_contexts(article_id):
            level = levels.get(assessment.get("category"))
            if level:
                contexts.append(
                    {
                        "citing_article_id": article_id,
                        "target_article_id": target["target_id"],
                        "section_name": context.get("section")
                        or context.get("section_name")
                        or "Unknown",
                        "context_text": context.get("context_text", ""),
                        "in_text_citation": context.get("in_text_citation", ""),
                        "classification": level,
                        "reasoning": assessment.get("justification", ""),
                    }
                )
        return contexts

    def _update_paper(self, article_id, properties):
        with self.driver.session(database=self.database) as session:
            record = session.run(
                """
                MATCH (a:Article {article_id: $article_id})
                SET a += $properties
                RETURN count(a) AS updated
            """,
                article_id=article_id,
                properties=properties,
            ).single()
            return record["updated"] == 1

    def store_impact_analysis(self, article_id: str, analysis: dict) -> bool:
        return self._update_paper(
            article_id,
            {
                "impact_analysis_json": json.dumps(analysis),
                "impact_classification": analysis["overall_classification"],
                "analyzed_at": datetime.now(UTC),
            },
        )

    def save_neo_impact_analysis(self, article_id: str, analysis: dict) -> bool:
        return self._update_paper(
            article_id,
            {
                "neo_impact_analysis_json": json.dumps(analysis),
                "neo_impact_classification": analysis["synthesis"]["overall_classification"],
                "neo_analyzed_at": datetime.now(UTC),
            },
        )

    def update_neo_reviewer_notes(self, article_id: str, notes: str) -> bool:
        return self._update_paper(article_id, {"neo_reviewer_notes": notes})

    def get_papers_needing_analysis(self, limit: int = 10) -> list[str]:
        return [
            p["article_id"]
            for p in self.get_problematic_papers()
            if p["impact_assessment"] == "NOT_PERFORMED"
        ][:limit]
