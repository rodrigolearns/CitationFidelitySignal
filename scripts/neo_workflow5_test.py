"""Run the paid reference-centric variant of workflow 5 on one eLife article."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elife_graph_builder.analyzers.neo_impact_analyzer import NeoImpactAnalyzer
from elife_graph_builder.config import Config
from elife_graph_builder.utils.xml_cache import cached_xml
from web_interface.backend.neo4j_client import Neo4jClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "article_id", nargs="?", default="89106", help="eLife article number (default 89106)"
    )
    article_id = parser.parse_args().article_id
    xml_path = cached_xml(Config.SAMPLES_DIR, article_id)
    if not xml_path:
        parser.error("Provide an eLife article with XML in data/samples.")
    with closing(Neo4jClient()) as graph:
        contexts = graph.get_analysis_contexts(article_id)
        if not contexts:
            parser.error("No assessed citation contexts for this paper.")
        print(f"Sending article excerpts to {Config.LLM_PROVIDER}. Provider charges may apply.")
        analyzer = NeoImpactAnalyzer()
        with closing(analyzer.client):
            result = analyzer.run_neo_analysis(article_id, xml_path, contexts)
        if not graph.save_neo_impact_analysis(article_id, result):
            raise SystemExit("Analysis could not be saved to the graph.")

    output = Config.DATA_DIR / "analysis" / f"neo_analysis_{article_id}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"References analyzed: {result['metadata']['total_references_analyzed']}")
    print(f"Missing references: {len(result['metadata']['skipped_references'])}")
    print(f"Model assessment: {result['synthesis']['overall_classification']}")
    print(result["synthesis"]["executive_summary"])
    print(f"Saved to Neo4j and {output}")


if __name__ == "__main__":
    main()
