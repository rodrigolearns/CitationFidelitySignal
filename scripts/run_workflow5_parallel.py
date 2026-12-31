#!/usr/bin/env python3
"""Run workflow 5 on unassessed papers from the local graph."""

import argparse
import logging
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.config import Config
from elife_graph_builder.data_ingestion.async_fetcher import AsyncELifeFetcher
from elife_graph_builder.graph.neo4j_importer import StreamingNeo4jImporter
from elife_graph_builder.impact_assessment import ImpactAssessmentWorkflow
from elife_graph_builder.utils.xml_cache import cached_xml
from elife_graph_builder.verification import (
    IMPACT_CATEGORIES,
    effective_classification,
    parse_contexts,
)


def get_problematic_papers(min_flags=5):
    """Rank unassessed citing papers by currently flagged citation contexts."""
    counts = Counter()
    with closing(StreamingNeo4jImporter()) as graph, graph.driver.session() as session:
        records = session.run("""
            MATCH (source:Article)-[c:CITES]->(:Article)
            WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
              AND coalesce(source.impact_classification, 'NOT_PERFORMED') = 'NOT_PERFORMED'
            RETURN source.article_id AS article_id, c.citation_contexts_json AS contexts_json
            ORDER BY article_id
        """)
        for record in records:
            contexts = parse_contexts(record["contexts_json"])
            if contexts is None:
                logging.warning("Invalid contexts for %s", record["article_id"])
                continue
            counts[record["article_id"]] += sum(
                effective_classification(context).get("category") in IMPACT_CATEGORIES
                for context in contexts
            )
    return [(article_id, count) for article_id, count in counts.most_common() if count >= min_flags]


def analyze_single_paper(article_id):
    """Restore a missing public source XML before running the assessment."""
    try:
        if cached_xml(Config.SAMPLES_DIR, article_id) is None:
            fetcher = AsyncELifeFetcher(Config.SAMPLES_DIR)
            if not fetcher.download_article_xml(article_id):
                raise ValueError("No citing XML available")
        with closing(ImpactAssessmentWorkflow()) as workflow:
            result = workflow.analyze_paper(article_id)
            print(f"{article_id}  {result.overall_classification}")
            return True
    except Exception as exc:
        logging.error("Assessment failed for %s (%s)", article_id, type(exc).__name__)
        return False


def main(default_limit=2, default_workers=2, default_min_flags=5):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Model requests send paper excerpts to your provider and may incur charges.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--limit", type=int, default=default_limit, help="Maximum papers")
    parser.add_argument("--workers", type=int, default=default_workers, help="Concurrent papers")
    parser.add_argument(
        "--min-flags", type=int, default=default_min_flags, help="Minimum flags per paper"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="List selected IDs without calling a model"
    )
    args = parser.parse_args()
    if min(args.limit, args.workers, args.min_flags) < 1:
        parser.error("Limit, workers and minimum flags must be positive")

    papers = get_problematic_papers(args.min_flags)[: args.limit]
    print(f"Selected {len(papers)} papers for workflow 5")
    for article_id, count in papers:
        print(f"  {article_id}  {count} flagged contexts")
    if args.dry_run or not papers:
        return 0
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(analyze_single_paper, [paper[0] for paper in papers]))
    print(f"{sum(results)} of {len(papers)} assessments completed")
    return int(not all(results))


if __name__ == "__main__":
    sys.exit(main())
