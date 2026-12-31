"""Workflow 3. Check flagged citation contexts against expanded evidence."""

import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import partial
from time import monotonic

from .classifiers.second_round_classifier import SecondRoundClassifier
from .config import Config
from .graph.neo4j_importer import StreamingNeo4jImporter
from .utils.xml_cache import cached_xml
from .verification import (
    COMPLETED,
    determination_for,
    needs_verification,
    parse_contexts,
)

logger = logging.getLogger(__name__)


def _map_workers(workers, function, items):
    """Keep the original context order even when requests finish out of order."""
    if workers == 1:
        yield from map(function, items)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            yield from pool.map(function, items)


def _record_result(context, result):
    """Replace the current result while retaining compact, auditable failures."""
    previous = context.get("second_round")
    history = []
    if previous is not None:
        previous = previous if isinstance(previous, dict) else {}
        if isinstance(previous.get("failure_history"), list):
            history = previous["failure_history"].copy()
        if determination_for(previous) == "FAILED":
            # Never copy legacy raw provider error strings into the history.
            reason = "Unusable legacy response."
            if previous.get("determination") == "FAILED":
                reason = previous.get("justification") or "Check failed."
            history.append(
                {
                    "determination": "FAILED",
                    "classified_at": previous.get("classified_at"),
                    "model_used": previous.get("model_used"),
                    "tokens_used": previous.get("tokens_used"),
                    "justification": reason,
                }
            )
    result["failure_history"] = history
    context["second_round"] = result


class FinalDeterminationPipeline:
    """Serial and parallel runs share eligibility, persistence and accounting."""

    def __init__(
        self,
        neo4j_uri: str = Config.NEO4J_URI,
        neo4j_user: str = Config.NEO4J_USER,
        neo4j_password: str = Config.NEO4J_PASSWORD,
        max_citation_workers: int = 1,
        max_context_workers: int = 1,
    ):
        if min(max_citation_workers, max_context_workers) < 1:
            raise ValueError("Worker counts must be positive")
        self.max_citation_workers = max_citation_workers
        self.max_context_workers = max_context_workers
        self.classifier = SecondRoundClassifier()

        # Keep --help and saved-data analysis independent of model downloads.
        from .retrievers import EnhancedEvidenceRetriever, TypeAwareEnhancedRetriever

        self.evidence_retriever = EnhancedEvidenceRetriever()
        self.type_aware_retriever = TypeAwareEnhancedRetriever(
            semantic=self.evidence_retriever.semantic
        )
        self.neo4j = StreamingNeo4jImporter(uri=neo4j_uri, user=neo4j_user, password=neo4j_password)

    def close(self):
        self.neo4j.close()

    def _get_suspicious_citations(self, limit: int | None = None) -> list[dict]:
        # Inspect every context. Legacy graphs can have second_round_classified
        # set on mixed-success edges. Apply the limit only after filtering and
        # rotate unresolved edges behind fresh work for subsequent small runs.
        query = """
            MATCH (source:Article)-[c:CITES]->(target:Article)
            WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
            RETURN source.article_id AS source_id, target.article_id AS target_id,
                   c.reference_id AS reference_id, c.citation_contexts_json AS contexts_json
            ORDER BY c.second_round_checked_at IS NOT NULL, c.second_round_checked_at,
                     source.pub_year DESC, source_id, target_id, reference_id
        """
        if limit is not None and limit < 1:
            raise ValueError("Batch size must be positive")

        citations = []
        with self.neo4j.driver.session() as session:
            for record in session.run(query):
                contexts = parse_contexts(record["contexts_json"])
                if contexts is None:
                    logger.warning(
                        "Cannot read citation contexts for %s → %s",
                        record["source_id"],
                        record["target_id"],
                    )
                    continue
                if any(needs_verification(context) for context in contexts):
                    citations.append(dict(record))
                    if len(citations) == limit:
                        break
        return citations

    def _get_article_xml(self, article_id: str) -> str | None:
        for directory in (Config.SAMPLES_DIR, Config.RAW_XML_DIR):
            path = cached_xml(directory, article_id)
            if path:
                return path.read_text(encoding="utf-8")
        return None

    def _process_single_context(self, context, target_xml, target_id):
        """Return the new result for one eligible context."""
        first = context["classification"]
        try:
            if not target_xml:
                return self._unresolved(first, "SKIPPED", "Reference XML unavailable.")

            citation_type = first.get("citation_type", "UNKNOWN")
            retriever = self.evidence_retriever
            options = {}
            if citation_type != "UNKNOWN":
                retriever = self.type_aware_retriever
                options["citation_type"] = citation_type
            abstract, evidence = retriever.retrieve_with_abstract(
                citation_context=context["context_text"],
                reference_xml=target_xml,
                top_n=15,
                min_similarity=0.5,
                **options,
            )
            if not evidence:
                return self._unresolved(first, "SKIPPED", "No evidence retrieved.")

            quality = self.evidence_retriever.assess_evidence_quality(
                evidence_segments=evidence, citation_context=context["context_text"]
            )
            result = self.classifier.classify_with_context(
                citation_context=context["context_text"],
                section=context.get("section", "Unknown"),
                reference_citation=f"Article {target_id}",
                abstract=abstract,
                evidence_segments=evidence,
                first_round_category=first["category"],
                first_round_confidence=first.get("confidence", 0.0),
                first_round_justification=first.get("justification", ""),
            )
            result.evidence_quality = quality
            return result.model_dump()
        except Exception as exc:
            reason = f"Context processing failed ({type(exc).__name__})."
            logger.warning("Reference %s: %s", target_id, reason)
            return self._unresolved(first, "FAILED", reason)

    @staticmethod
    def _unresolved(first: dict, status: str, reason: str) -> dict:
        """Failures and skips before the provider call have no model verdict."""
        return {
            "determination": status,
            "category": None,
            "confidence": None,
            "recommendation": None,
            "justification": reason,
            "user_overview": reason,
            "classified_at": datetime.now(UTC).isoformat(),
            "first_round_category": first["category"],
            "first_round_confidence": first.get("confidence"),
        }

    def _process_citation_parallel(self, citation_data: dict) -> Counter:
        contexts = json.loads(citation_data["contexts_json"])
        pending = [ctx for ctx in contexts if needs_verification(ctx)]
        if not pending:
            return Counter()

        target_id = citation_data["target_id"]
        try:
            target_xml = self._get_article_xml(target_id)
            verify = partial(
                self._process_single_context, target_xml=target_xml, target_id=target_id
            )
            results = _map_workers(self.max_context_workers, verify, pending)
            counts = Counter()
            for context, result in zip(pending, results, strict=True):
                _record_result(context, result)
                counts[determination_for(result).lower()] += 1

            # Do not silently overwrite a manual review or count a verdict
            # that did not make it into the graph.
            with self.neo4j.driver.session() as session:
                saved = session.run(
                    """
                    MATCH (s:Article {article_id: $source_id})-[c:CITES]->(t:Article {article_id: $target_id})
                    WHERE c.reference_id = $ref_id AND c.citation_contexts_json = $original
                    SET c.citation_contexts_json = $contexts_json,
                        c.second_round_classified = $complete,
                        c.second_round_checked_at = datetime()
                    RETURN count(c) AS updated
                    """,
                    source_id=citation_data["source_id"],
                    target_id=target_id,
                    ref_id=citation_data["reference_id"],
                    original=citation_data["contexts_json"],
                    contexts_json=json.dumps(contexts),
                    complete=all(
                        determination_for(ctx["second_round"]) in COMPLETED for ctx in pending
                    ),
                ).single()
                if not saved or saved["updated"] != 1:
                    raise RuntimeError("Citation changed or disappeared during verification")
        except Exception as exc:
            logger.error(
                "Could not verify or store reference %s (%s)", target_id, type(exc).__name__
            )
            return Counter(failed=len(pending))

        counts["contexts"] = counts["confirmed"] + counts["corrected"]
        counts["processed"] = int(counts["contexts"] == len(pending))
        return counts

    def process_citation(self, source_id, target_id, reference_id, contexts_json_str) -> bool:
        """Keep the original single-citation API for callers outside the CLI."""
        counts = self._process_citation_parallel(
            {
                "source_id": source_id,
                "target_id": target_id,
                "reference_id": reference_id,
                "contexts_json": contexts_json_str,
            }
        )
        return bool(counts["processed"])

    def run(self, batch_size: int | None = 5) -> dict:
        start = monotonic()
        citations = self._get_suspicious_citations(limit=batch_size)
        counts = Counter()
        for index, result in enumerate(
            _map_workers(self.max_citation_workers, self._process_citation_parallel, citations), 1
        ):
            counts.update(result)
            if index % 10 == 0:
                logger.info("Checked %s of %s citation edges", index, len(citations))

        completed = counts["contexts"]
        logger.info(
            "Second pass across %d edges: %d completed (%d confirmed, %d revised), %d failed, %d skipped",
            len(citations),
            completed,
            counts["confirmed"],
            counts["corrected"],
            counts["failed"],
            counts["skipped"],
        )
        if completed:
            logger.info(
                "Model revision rate among completed checks: %.1f%%",
                counts["corrected"] * 100 / completed,
            )

        return {
            "total": len(citations),
            "processed": counts["processed"],
            "attempted": completed + counts["failed"],
            "contexts_processed": completed,
            "confirmed": counts["confirmed"],
            "corrected": counts["corrected"],
            "failed": counts["failed"],
            "skipped": counts["skipped"],
            "elapsed_seconds": monotonic() - start,
        }
