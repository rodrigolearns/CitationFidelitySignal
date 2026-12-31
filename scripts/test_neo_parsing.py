"""Check reference assessment parsing using an illustrative offline response."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elife_graph_builder.analyzers.neo_impact_analyzer import (
    NeoImpactAnalyzer,
    ReferenceAssessment,
    parse_assessment,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Make a paid request to the configured provider."
    )
    args = parser.parse_args()
    example = {
        "color_rating": "MODERATE_CONCERN",
        "impact_statement": "The claim exceeds the scope of the study.",
        "specific_issues": ["The sample was limited to adults."],
        "consequences": "The cited result may not extend to children.",
        "sections_affected": ["Introduction"],
    }
    response = json.dumps(example)
    if args.live:
        analyzer = NeoImpactAnalyzer()
        with closing(analyzer.client):
            response = analyzer._call_llm(f"Return only this exact JSON:\n{response}")
    parsed = parse_assessment(response, ReferenceAssessment)
    if parsed["color_rating"] != example["color_rating"]:
        raise SystemExit("Unexpected color rating")
    print("Reference assessment parsed successfully.")


if __name__ == "__main__":
    main()
