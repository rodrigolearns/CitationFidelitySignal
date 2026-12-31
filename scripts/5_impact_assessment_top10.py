#!/usr/bin/env python3
"""Assess up to ten papers ranked by current flags in the local graph."""

from run_workflow5_parallel import main

if __name__ == "__main__":
    raise SystemExit(main(default_limit=10, default_workers=5, default_min_flags=2))
