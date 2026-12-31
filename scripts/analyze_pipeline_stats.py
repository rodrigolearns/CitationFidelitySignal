#!/usr/bin/env python3
"""Summarize the current graph, with one outcome per citation context."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.config import Config
from elife_graph_builder.graph.neo4j_importer import StreamingNeo4jImporter
from elife_graph_builder.verification import (
    COMPLETED,
    SUSPICIOUS_CATEGORIES,
    determination_for,
    needs_verification,
    parse_contexts,
)

DEFAULT_OUTPUT = Config.DATA_DIR / "analysis" / "pipeline_stats.json"


def summarize_contexts(contexts):
    """Count current outcomes separately from prior failed attempts."""
    classifications = Counter()
    types = Counter()
    determinations = Counter()
    recommendations = Counter()
    categories = Counter()
    total = confidence_count = 0
    confidence_sum = 0.0
    failed = skipped = pending = previous_failures = 0

    for context in contexts:
        total += 1
        first = context.get("classification")
        category = first.get("category") if isinstance(first, dict) else None
        if isinstance(category, str) and category not in (
            "",
            "ERROR",
            "EVAL_FAILED",
            "INCOMPLETE_REFERENCE_DATA",
        ):
            classifications[category] += 1
            if isinstance(first.get("citation_type"), str):
                types[first["citation_type"]] += 1
            score = first.get("confidence")
            if isinstance(score, (int, float)) and 0 <= score <= 1:
                confidence_sum += score
                confidence_count += 1

        result = context.get("second_round")
        outcome = determination_for(result)
        if isinstance(result, dict) and isinstance(result.get("failure_history"), list):
            previous_failures += len(result["failure_history"])
        if outcome in COMPLETED:
            determinations[outcome] += 1
            categories[result["category"]] += 1
            if isinstance(result.get("recommendation"), str):
                recommendations[result["recommendation"]] += 1
        elif outcome == "FAILED":
            failed += 1
        elif outcome == "SKIPPED":
            skipped += 1
        elif needs_verification(context):
            pending += 1

    completed = sum(determinations.values())
    return {
        "total_contexts": total,
        "classification_distribution": dict(classifications),
        "first_round_unresolved": total - sum(classifications.values()),
        "citation_type_distribution": dict(types),
        "avg_confidence": confidence_sum / confidence_count if confidence_count else None,
        "determination_distribution": dict(determinations),
        "recommendation_distribution": dict(recommendations),
        "second_round_categories": dict(categories),
        "second_round_attempted": completed + failed,
        "second_round_total": completed,  # Historical field, now counts completed checks only.
        "second_round_completed": completed,
        "second_round_failed": failed,
        "second_round_skipped": skipped,
        "second_round_pending": pending,
        "second_round_previous_failures": previous_failures,
        "second_round_revision_rate": determinations["CORRECTED"] / completed
        if completed
        else None,
    }


def get_pipeline_stats(neo4j):
    queries = {
        "total_articles": "MATCH (a:Article) RETURN count(a) AS total",
        "total_citations": "MATCH ()-[c:CITES]->() RETURN count(c) AS total",
        "citing_articles": "MATCH (a:Article)-[:CITES]->() RETURN count(DISTINCT a) AS total",
        "referenced_only_articles": """
            MATCH (a:Article)<-[:CITES]-()
            WHERE NOT (a)-[:CITES]->()
            RETURN count(DISTINCT a) AS total
        """,
        "qualified_citations": """
            MATCH ()-[c:CITES]->() WHERE c.qualified = true RETURN count(c) AS total
        """,
    }
    with neo4j.driver.session() as session:
        stats = {key: session.run(query).single()["total"] for key, query in queries.items()}
        records = session.run("""
            MATCH ()-[c:CITES]->()
            WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
            RETURN c.citation_contexts_json AS contexts_json
        """)
        stats["unreadable_edges"] = 0

        def all_contexts():
            for record in records:
                contexts = parse_contexts(record["contexts_json"])
                if contexts is None:
                    stats["unreadable_edges"] += 1
                else:
                    yield from contexts

        stats.update(summarize_contexts(all_contexts()))
    return stats


def _distribution(title, values):
    print(f"\n{title}")
    total = sum(values.values())
    for label, count in sorted(values.items(), key=lambda item: -item[1]):
        print(f"  {label:<26} {count:>6,}  {count / total:>6.1%}")


def print_report(stats):
    print("\nCITATION FIDELITY SIGNAL  /  GRAPH SNAPSHOT")
    print(f"  Articles                   {stats['total_articles']:,}")
    print(f"  Citing articles            {stats['citing_articles']:,}")
    print(f"  Referenced only            {stats['referenced_only_articles']:,}")
    print(f"  Citation edges             {stats['total_citations']:,}")
    print(f"  Qualified edges            {stats['qualified_citations']:,}")
    print(f"  Citation contexts          {stats['total_contexts']:,}")
    if stats.get("unreadable_edges"):
        print(f"  Unreadable edges omitted   {stats['unreadable_edges']:,}")

    first = stats["classification_distribution"]
    _distribution("First-pass categories", first)
    _distribution("Citation types", stats["citation_type_distribution"])
    flagged = sum(first.get(category, 0) for category in SUSPICIOUS_CATEGORIES)
    print(f"\nFlagged for review: {flagged:,} of {sum(first.values()):,} first-pass judgments")
    print(f"Unresolved first-pass checks: {stats['first_round_unresolved']:,}")
    if stats["avg_confidence"] is not None:
        print(f"Average model confidence: {stats['avg_confidence']:.1%}")

    print("\nSecond pass  /  latest outcome per flagged context")
    for field in ("attempted", "completed", "failed", "skipped", "pending"):
        print(f"  {field.capitalize():<26} {stats['second_round_' + field]:>6,}")
    print(f"  Earlier failed attempts    {stats['second_round_previous_failures']:>6,}")

    rate = stats["second_round_revision_rate"]
    if rate is None:
        print("No completed second-pass judgments.")
        return
    _distribution("Determinations", stats["determination_distribution"])
    _distribution("Recommendations", stats["recommendation_distribution"])
    _distribution("Second-pass categories", stats["second_round_categories"])
    print(f"\nModel revision rate among completed checks: {rate:.1%}")
    print("Independent accuracy requires human judgments.")


def save_stats_json(stats, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(f"\nStatistics saved to {output_path}")


def write_report(neo4j, output_path=DEFAULT_OUTPUT):
    stats = get_pipeline_stats(neo4j)
    print_report(stats)
    save_stats_json(stats, output_path)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="JSON report path")
    args = parser.parse_args()
    neo4j = StreamingNeo4jImporter(Config.NEO4J_URI, Config.NEO4J_USER, Config.NEO4J_PASSWORD)
    try:
        write_report(neo4j, args.output)
    finally:
        neo4j.close()


if __name__ == "__main__":
    main()
