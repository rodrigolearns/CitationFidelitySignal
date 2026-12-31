#!/usr/bin/env python3
"""Workflow 2. Screen citations and contexts concurrently."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from elife_graph_builder.rapid_screening import (
    ParallelClassificationPipeline as ParallelClassificationPipeline,
    main,
)

if __name__ == "__main__":
    raise SystemExit(main(parallel=True))
