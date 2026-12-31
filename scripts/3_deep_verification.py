#!/usr/bin/env python3
"""Workflow 3. Verify flagged contexts, then generate the workflow 4 report."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.config import Config
from elife_graph_builder.deep_verification import FinalDeterminationPipeline
from elife_graph_builder.utils.logging_config import setup_logging
from elife_graph_builder.utils.xml_cleanup import cleanup_all_xmls
from scripts.analyze_pipeline_stats import write_report


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/3_deep_verification.py --batch-size 5
  python scripts/3_deep_verification.py --all

Failed and skipped checks remain eligible on the next run.
Model requests send paper text to the configured provider and can incur charges.
""",
    )
    parser.add_argument(
        "--batch-size", type=int, default=5, help="Eligible citation edges (default 5)"
    )
    parser.add_argument(
        "--all", action="store_true", help="Check all eligible edges, ignoring --batch-size"
    )
    parser.add_argument("--neo4j-uri", default=Config.NEO4J_URI)
    parser.add_argument("--neo4j-user", default=Config.NEO4J_USER)
    parser.add_argument("--neo4j-password", default=Config.NEO4J_PASSWORD)
    parser.add_argument(
        "--enable-cleanup",
        action="store_true",
        help="Delete all sample XMLs when no flagged contexts remain unresolved",
    )
    args = parser.parse_args()
    if not args.all and args.batch_size < 1:
        parser.error("--batch-size must be positive")

    logger = setup_logging("deep_verification")
    pipeline = FinalDeterminationPipeline(
        neo4j_uri=args.neo4j_uri,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
    )
    try:
        run = pipeline.run(batch_size=None if args.all else args.batch_size)
        stats = write_report(pipeline.neo4j)
        if args.enable_cleanup:
            if (
                run["failed"]
                or stats["unreadable_edges"]
                or any(stats["second_round_" + key] for key in ("failed", "pending", "skipped"))
            ):
                logger.warning("Keeping XMLs for pending checks and retries.")
            else:
                cleanup_all_xmls(Config.SAMPLES_DIR)
        return int(run["failed"] > 0)
    finally:
        pipeline.close()


if __name__ == "__main__":
    raise SystemExit(main())
