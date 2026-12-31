#!/usr/bin/env python3
"""Workflow 3. Run second-pass checks concurrently across citations and contexts."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.config import Config
from elife_graph_builder.deep_verification import FinalDeterminationPipeline
from elife_graph_builder.utils.logging_config import setup_logging


class ParallelDeepVerificationPipeline(FinalDeterminationPipeline):
    """Retain the parallel entry point while sharing serial retry semantics."""

    def __init__(
        self,
        neo4j_uri: str = Config.NEO4J_URI,
        neo4j_user: str = Config.NEO4J_USER,
        neo4j_password: str = Config.NEO4J_PASSWORD,
        max_citation_workers: int = 50,
        max_context_workers: int = 3,
    ):
        super().__init__(
            neo4j_uri, neo4j_user, neo4j_password, max_citation_workers, max_context_workers
        )

    def run_parallel(self, batch_size: int | None = 100) -> dict:
        return self.run(batch_size)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Model requests send paper text to the configured provider and can incur charges.",
    )
    parser.add_argument(
        "--batch-size", type=int, default=100, help="Eligible citation edges (default 100)"
    )
    parser.add_argument(
        "--citation-workers", type=int, default=50, help="Concurrent edges (default 50)"
    )
    parser.add_argument(
        "--context-workers", type=int, default=3, help="Concurrent contexts per edge (default 3)"
    )
    parser.add_argument(
        "--all", action="store_true", help="Check all eligible edges, ignoring --batch-size"
    )
    args = parser.parse_args()
    if min(args.citation_workers, args.context_workers) < 1:
        parser.error("Worker counts must be positive")
    if not args.all and args.batch_size < 1:
        parser.error("--batch-size must be positive")

    logger = setup_logging("deep_verification_parallel")
    logger.info("Maximum concurrent calls: %d", args.citation_workers * args.context_workers)
    pipeline = ParallelDeepVerificationPipeline(
        max_citation_workers=args.citation_workers,
        max_context_workers=args.context_workers,
    )
    try:
        stats = pipeline.run_parallel(batch_size=None if args.all else args.batch_size)
        logger.info("Elapsed time: %.1f seconds", stats["elapsed_seconds"])
        return int(stats["failed"] > 0)
    finally:
        pipeline.close()


if __name__ == "__main__":
    raise SystemExit(main())
