"""Shared rules for reading second-pass outcomes, including pre-fix graphs.

Keep this module dependency free. The viewer can inspect saved data without
installing any of the model or retrieval libraries.
"""

import json

# Workflow 5 uses the narrower set for paper-level impact review.
IMPACT_CATEGORIES = frozenset(
    {
        "CONTRADICT",
        "NOT_SUBSTANTIATE",
        "OVERSIMPLIFY",
        "MISQUOTE",
    }
)
SUSPICIOUS_CATEGORIES = IMPACT_CATEGORIES | {"IRRELEVANT"}
COMPLETED = ("CONFIRMED", "CORRECTED")


def parse_contexts(raw: str) -> list[dict] | None:
    """Keep damaged graph records separate from provider and retrieval failures."""
    try:
        contexts = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(contexts, list) or not all(isinstance(ctx, dict) for ctx in contexts):
        return None
    return contexts


def determination_for(result: dict | None) -> str | None:
    """Return a context's current outcome. None means it has not been checked."""
    if result is None:
        return None
    if not isinstance(result, dict):
        return "FAILED"

    # Older graph exports stored provider and JSON errors as CONFIRMED with
    # the first-pass category copied into the second-pass result.
    if str(result.get("justification", "")).lstrip().startswith("EVAL_FAILED"):
        return "FAILED"
    determination = result.get("determination")
    if determination == "SKIPPED":
        return "SKIPPED"
    category = result.get("category")
    if (
        determination not in COMPLETED
        or not isinstance(category, str)
        or not category.strip()
        or category in ("ERROR", "EVAL_FAILED")
    ):
        return "FAILED"
    return determination


def needs_verification(context: dict) -> bool:
    """Retry unresolved flagged contexts, leaving all completed ones alone."""
    first = context.get("classification")
    return (
        isinstance(first, dict)
        and isinstance(first.get("category"), str)
        and first.get("category") in SUSPICIOUS_CATEGORIES
        and determination_for(context.get("second_round")) not in COMPLETED
    )


def effective_classification(context: dict) -> dict:
    """Use a first-pass label only until a second check is recorded.

    An unresolved check leaves the original label visible in the history,
    but it cannot count as a verdict in downstream analyses.
    """
    result = context.get("second_round")
    if result is None:
        first = context.get("classification")
        return first if isinstance(first, dict) else {}
    return result if determination_for(result) in COMPLETED else {}
