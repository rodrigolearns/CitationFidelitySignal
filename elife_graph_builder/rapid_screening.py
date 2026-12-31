"""Workflow 2. Screen retrieved passages, retaining context and review data."""

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import partial
from time import monotonic

from .classifiers import LLMClassifier
from .graph.neo4j_importer import StreamingNeo4jImporter
from .models import CitationContext
from .utils.logging_config import setup_logging
from .verification import parse_contexts

logger = logging.getLogger(__name__)


def needs_screening(context):
    """Retry only unresolved contexts with retrieved evidence."""
    previous = context.get("classification")
    if previous is not None and not isinstance(previous, dict):
        return False
    category = (previous or {}).get("category")
    return bool(context.get("evidence_segments")) and category in (None, "ERROR", "EVAL_FAILED")


def _map_with_workers(function, items, workers):
    if workers == 1 or len(items) <= 1:
        return list(map(function, items))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Keep citation and context order stable even if requests finish out of order.
        return list(pool.map(function, items))


class CitationClassificationPipeline:
    def __init__(
        self,
        neo4j_uri=None,
        neo4j_user=None,
        neo4j_password=None,
        max_citation_workers=1,
        max_context_workers=1,
    ):
        self.classifier = LLMClassifier()
        self.neo4j = StreamingNeo4jImporter(neo4j_uri, neo4j_user, neo4j_password)
        self.max_citation_workers = max_citation_workers
        self.max_context_workers = max_context_workers

    def close(self):
        self.neo4j.close()

    def get_unclassified_citations(self, limit=None):
        # Apply the limit after skipping edges without evidence. Otherwise a single
        # empty reference at the front of the queue can starve every later batch.
        query = """
            MATCH (source:Article)-[c:CITES]->(target:Article)
            WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
              AND coalesce(c.classified, false) = false
            RETURN source.article_id AS source_id, target.article_id AS target_id,
                   target.authors AS target_authors, target.pub_year AS target_year,
                   c.reference_id AS ref_id, c.citation_contexts_json AS contexts_json
            ORDER BY c.classified_at IS NOT NULL, c.classified_at,
                     source.pub_year DESC, source_id, target_id, ref_id
        """
        selected = []
        with self.neo4j.driver.session() as session:
            for record in session.run(query):
                contexts = parse_contexts(record["contexts_json"])
                if contexts is None:
                    logger.warning("Skipping damaged citation data for %s", record["source_id"])
                    continue
                if any(needs_screening(ctx) for ctx in contexts):
                    selected.append(dict(record))
                    if len(selected) == limit:
                        break
        return selected

    @staticmethod
    def format_citation_string(authors, year):
        authors = authors or ["Unknown"]
        name = " and ".join(authors) if len(authors) <= 2 else f"{authors[0]} et al."
        return f"{name} ({year or 'n.d.'})"

    def _classify(self, original, citation):
        if not needs_screening(original):
            return original, 0
        try:
            context = CitationContext.model_validate(
                {
                    **original,
                    "source_article_id": citation["source_id"],
                    "target_article_id": citation["target_id"],
                    "ref_id": citation["ref_id"],
                }
            )
            label = context.in_text_citation or self.format_citation_string(
                citation.get("target_authors"), citation.get("target_year")
            )
            screening = self.classifier.classify_context(
                citation_format=label, context=context, reference_article_id=citation["target_id"]
            )
            result = screening.model_dump()
        except Exception as exc:
            # Provider errors can contain credentials or paper text. Keep only the type.
            logger.warning("First pass failed (%s)", type(exc).__name__)
            result = {
                "category": "EVAL_FAILED",
                "confidence": 0.0,
                "justification": f"Screening failed ({type(exc).__name__})",
                "classified_at": datetime.now(timezone.utc).isoformat(),
            }

        previous = original.get("classification") or {}
        for field in ("manually_reviewed", "user_classification", "user_comment"):
            if field in previous:
                result[field] = previous[field]
        return {**original, "classification": result}, result.get("tokens_used") or 0

    def classify_citation(self, citation_data):
        original = citation_data["contexts_json"]
        results = _map_with_workers(
            partial(self._classify, citation=citation_data),
            json.loads(original),
            self.max_context_workers,
        )
        contexts = [item[0] for item in results]
        tokens = sum(item[1] for item in results)
        failed = any(needs_screening(ctx) for ctx in contexts)
        try:
            # Match the exact reference, and never overwrite a concurrent human review.
            with self.neo4j.driver.session() as session:
                saved = session.run(
                    """
                    MATCH (s:Article {article_id: $source_id})-[c:CITES {reference_id: $ref_id}]->
                          (t:Article {article_id: $target_id})
                    WHERE c.citation_contexts_json = $original
                    SET c.citation_contexts_json = $contexts_json, c.classified = $complete,
                        c.classified_at = datetime()
                    RETURN count(c) AS updated
                    """,
                    source_id=citation_data["source_id"],
                    target_id=citation_data["target_id"],
                    ref_id=citation_data["ref_id"],
                    original=original,
                    contexts_json=json.dumps(contexts),
                    complete=not failed,
                ).single()
                if saved["updated"] != 1:
                    logger.warning("Citation changed during screening. Rerun to retry.")
                    failed = True
        except Exception as exc:
            logger.error("Could not save screening (%s)", type(exc).__name__)
            failed = True
        return {"processed": int(not failed), "failed": int(failed), "tokens": tokens}

    def run(self, batch_size=10):
        if batch_size < 1:
            raise ValueError("Batch size must be positive")
        start = monotonic()
        citations = self.get_unclassified_citations(limit=batch_size)
        results = _map_with_workers(self.classify_citation, citations, self.max_citation_workers)
        return {
            "total": len(results),
            "processed": sum(item["processed"] for item in results),
            "failed": sum(item["failed"] for item in results),
            "total_tokens": sum(item["tokens"] for item in results),
            "elapsed_seconds": monotonic() - start,
        }


class ParallelClassificationPipeline(CitationClassificationPipeline):
    """Preserve the parallel script's configuration and entry point."""

    def __init__(
        self,
        neo4j_uri=None,
        neo4j_user=None,
        neo4j_password=None,
        max_citation_workers=50,
        max_context_workers=3,
    ):
        super().__init__(
            neo4j_uri, neo4j_user, neo4j_password, max_citation_workers, max_context_workers
        )

    def run_parallel(self, batch_size=25):
        return self.run(batch_size)


def main(parallel=False):
    parser = argparse.ArgumentParser(
        description="Screen qualified eLife citations. Reruns retry failed contexts.",
        epilog="Model requests send paper text to the configured provider and can incur charges.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=25 if parallel else 10,
        help="Maximum number of citation edges",
    )
    if parallel:
        parser.add_argument("--citation-workers", type=int, default=50, help="Concurrent edges")
        parser.add_argument(
            "--context-workers", type=int, default=3, help="Concurrent contexts per edge"
        )
    args = parser.parse_args()
    if min(vars(args).values()) < 1:
        parser.error("Batch size and worker counts must be positive")

    log = setup_logging("rapid_screening")
    if parallel:
        pipeline = ParallelClassificationPipeline(
            max_citation_workers=args.citation_workers, max_context_workers=args.context_workers
        )
    else:
        pipeline = CitationClassificationPipeline()
    try:
        stats = pipeline.run(args.batch_size)
        log.info(
            "Edges: %(total)d, processed: %(processed)d, failed: %(failed)d, "
            "tokens: %(total_tokens)d, elapsed: %(elapsed_seconds).1fs",
            stats,
        )
        return int(stats["failed"] > 0)
    finally:
        pipeline.close()
