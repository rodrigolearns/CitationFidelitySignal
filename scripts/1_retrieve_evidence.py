#!/usr/bin/env python3
"""Attach citation windows and candidate passages to cached graph edges."""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.evidence_retrieval import run_qualification_pipeline


def main():
    parser = argparse.ArgumentParser(
        description="Extract citation contexts and retrieve evidence with BM25 and MiniLM. "
        "First use downloads model weights. No provider key is needed."
    )
    parser.add_argument(
        "--limit", type=int, default=10, help="Maximum edges to process (default: 10)"
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stats = run_qualification_pipeline(limit=args.limit)
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
