"""
Workflow 5: Impact Assessment & Reporting

Orchestrates the comprehensive two-phase analysis process:

Phase A: Citation Analysis
- Deep reading of full papers (citing + references)
- Assessment of each miscitation's validity and impact

Phase B: Synthesis & Reporting
- Pattern detection across citations
- Comprehensive impact report generation
- Strategic recommendations for reviewers and readers
"""

import logging
from datetime import datetime, UTC

from lxml import etree
from pathlib import Path
from typing import Optional, Dict

from .extractors.enhanced_context_extractor import EnhancedContextExtractor
from .matchers.relationship_matcher import RelationshipMatcher
from .classifiers.deep_reading_analyzer import CitationAnalyzer
from .analyzers.impact_analyzer import ImpactSynthesizer
from .graph.neo4j_importer import StreamingNeo4jImporter
from .models import ProblematicPaperAnalysis
from .config import Config
from .parsers.jats_parser import JATSParser
from .utils.xml_cache import cached_xml
from .verification import IMPACT_CATEGORIES, effective_classification, parse_contexts

logger = logging.getLogger(__name__)


class ImpactAssessmentWorkflow:
    """Orchestrate Workflow 5: Impact Assessment & Reporting."""
    
    def __init__(
        self,
        use_batch_api: bool = False,
        samples_dir: Optional[Path] = None
    ):
        """
        Initialize workflow.
        
        Args:
            use_batch_api: Legacy flag. Synthesis is synchronous.
            samples_dir: Directory containing XML files
        """
        self.samples_dir = samples_dir or Config.SAMPLES_DIR
        
        # Initialize components
        self.extractor = EnhancedContextExtractor()
        self.matcher = RelationshipMatcher()
        self.citation_analyzer = CitationAnalyzer(use_caching=True)
        self.impact_synthesizer = ImpactSynthesizer(use_batch_api=use_batch_api)
        self.neo4j = StreamingNeo4jImporter(
            Config.NEO4J_URI,
            Config.NEO4J_USER,
            Config.NEO4J_PASSWORD
        )
        
        # Set up logging with dedicated file
        self.logger = logging.getLogger(__name__)
        self._setup_logging()
    
    def _setup_logging(self):
        """Set up dedicated log file for Workflow 5 that captures ALL components."""
        
        # Create logs directory if it doesn't exist
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        
        # Create log file with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = log_dir / f"workflow5_impact_assessment_{timestamp}.log"
        
        # Configure file handler
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)
        
        # Create formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(formatter)
        
        # Get the ROOT logger for the entire elife_graph_builder package
        # This ensures ALL loggers in this package write to the file
        root_package_logger = logging.getLogger('elife_graph_builder')
        root_package_logger.addHandler(file_handler)
        root_package_logger.setLevel(logging.DEBUG)
        
        # Also add to this specific logger
        self._file_handler = file_handler
        self.logger.setLevel(logging.DEBUG)
        
        # Write initial log message
        self.logger.info("=" * 80)
        self.logger.info(f"📝 Workflow 5: Impact Assessment - Log Started")
        self.logger.info(f"Log file: {log_file}")
        self.logger.info("=" * 80)
        
        self.log_file = log_file
    
    def analyze_paper(self, article_id: str) -> ProblematicPaperAnalysis:
        """
        Run complete Workflow 5 analysis for a single paper.
        
        Args:
            article_id: Article ID of the problematic paper
        
        Returns:
            ProblematicPaperAnalysis object
        """
        self.logger.info(f"🎯 Workflow 5: Impact Assessment - Starting for article {article_id}")
        
        try:
            # Step 1: Gather enriched data
            data = self._gather_enriched_data(article_id)
            
            if not data:
                raise ValueError(f"Could not gather data for article {article_id}")
            
            # Step 2: Phase A - Citation Analysis
            self.logger.info("📖 Phase A: Citation Analysis - Reading full papers...")
            phase_a_assessments = self.citation_analyzer.analyze(
                data['citing_paper'],
                data['problematic_citations'],
                data['reference_papers']
            )
            
            # Step 3: Phase B - Synthesis & Reporting
            self.logger.info("🔗 Phase B: Synthesis & Reporting - Detecting patterns...")
            phase_b_analysis = self.impact_synthesizer.generate_complete_analysis(
                data['paper_metadata'],
                phase_a_assessments,
                data['problematic_citations']
            )
            
            # Step 4: Package results
            analysis = ProblematicPaperAnalysis(
                article_id=article_id,
                analysis_triggered_at=data['timestamp'],
                citing_paper_metadata=data['paper_metadata'],
                problematic_citations_count=len(data['problematic_citations']),
                total_citations_count=data['total_citations'],
                phase_a_assessments=phase_a_assessments,
                phase_b_analysis=phase_b_analysis,
                overall_classification=phase_b_analysis.overall_classification,
                report_generated_at=datetime.now(UTC).isoformat(),
                model_used=f"{self.citation_analyzer.model}/{self.impact_synthesizer.model}"
            )
            
            # Step 5: Store in Neo4j
            self.logger.info("💾 Storing results in Neo4j...")
            self.neo4j.store_impact_analysis(article_id, analysis.model_dump())
            
            self.logger.info(f"✅ Workflow 5: Complete - Classification: {analysis.overall_classification}")
            return analysis
            
        except Exception as e:
            self.logger.error("Analysis failed for %s (%s)", article_id, type(e).__name__)
            raise
    
    def _gather_enriched_data(self, article_id: str) -> Optional[Dict]:
        """
        Gather all enriched data needed for analysis.
        
        This extracts:
        - Citing paper metadata and relevant sections
        - All problematic citations with context and relationships
        - Reference papers with relevant sections
        
        Returns:
            Dict with all required data
        """
        
        self.logger.info(f"Gathering data for article {article_id}...")
        
        # Get citing paper XML
        citing_xml = cached_xml(self.samples_dir, article_id)
        if not citing_xml:
            self.logger.error(f"Missing XML for {article_id} in {self.samples_dir}")
            return None
        
        # Extract citing paper metadata
        citing_metadata = self._extract_paper_metadata(citing_xml)
        
        # Get problematic citations from Neo4j
        problematic_citations, total_contexts = self._get_problematic_citations(article_id)
        
        if not problematic_citations:
            self.logger.warning(f"No problematic citations found for {article_id}")
            return None
        
        # Enrich citation contexts with locations and relationships
        enriched_citations = []
        for citation in problematic_citations:
            enriched = self._enrich_citation_context(citation, citing_xml, citing_metadata)
            if enriched:
                enriched_citations.append(enriched)
        
        # Extract relevant sections from all reference papers
        reference_papers = {}
        for citation in enriched_citations:
            ref_id = citation['target_article_id']
            ref_xml = cached_xml(self.samples_dir, ref_id)
            if not ref_xml:
                raise ValueError(f"Missing XML for cited paper {ref_id}")
            if ref_id not in reference_papers:
                reference_papers[ref_id] = {
                    "title": self._extract_paper_metadata(ref_xml)["title"],
                    "sections": {},
                }
            sections = self.extractor.extract_relevant_sections(
                ref_xml, citation["section"], citation["classification"].get("citation_type", "UNKNOWN")
            )
            if not sections:
                raise ValueError(f"No relevant sections available for paper {ref_id}")
            reference_papers[ref_id]["sections"].update(sections)

        return {
            'citing_paper': {
                'article_id': article_id,
                'title': citing_metadata['title'],
                'authors': [a['name'] for a in citing_metadata['authors']],
                'doi': citing_metadata.get('doi', ''),
                'sections': self.extractor.extract_full_sections(citing_xml)
            },
            'paper_metadata': {
                'article_id': article_id,
                'title': citing_metadata['title'],
                'authors': [a['name'] for a in citing_metadata['authors']],
                'doi': citing_metadata.get('doi', ''),
                'total_citations': total_contexts
            },
            'problematic_citations': enriched_citations,
            'reference_papers': reference_papers,
            'total_citations': total_contexts,
            'timestamp': datetime.now(UTC).isoformat()
        }
    
    def _extract_paper_metadata(self, xml_path: Path) -> Dict:
        """Extract paper metadata from XML."""
        authors = self.extractor.extract_authors_with_affiliations(xml_path)
        metadata = JATSParser().extract_metadata(etree.parse(str(xml_path)).getroot(), xml_path)
        return {"title": metadata.title, "authors": authors, "doi": metadata.doi}

    def _get_problematic_citations(self, article_id: str) -> tuple[list[dict], int]:
        """Select current flags, while counting all qualified contexts separately."""
        with self.neo4j.driver.session() as session:
            result = session.run("""
                MATCH (source:Article {article_id: $article_id})-[c:CITES]->(target:Article)
                WHERE c.qualified = true AND c.citation_contexts_json IS NOT NULL
                RETURN target.article_id AS target_id, c.reference_id AS ref_id,
                       c.citation_contexts_json AS contexts_json
                ORDER BY target_id, ref_id
            """, article_id=article_id)
            problematic = []
            total = 0
            for record in result:
                contexts = parse_contexts(record["contexts_json"])
                if contexts is None:
                    raise ValueError("Cannot assess a paper with damaged citation data")
                for ctx in contexts:
                    total += 1
                    latest = effective_classification(ctx)
                    if latest.get("category") in IMPACT_CATEGORIES:
                        problematic.append({
                            **ctx,
                            "target_article_id": record["target_id"],
                            "ref_id": record["ref_id"],
                            "classification": latest,
                        })
            return problematic, total

    def _enrich_citation_context(
        self,
        citation: Dict,
        citing_xml: Path,
        citing_metadata: Dict
    ) -> Optional[Dict]:
        """Enrich citation with location and relationship data."""
        # Get citation location (ref_id might be empty, use section as fallback)
        ref_id = citation.get('ref_id', '')
        location = None
        
        if ref_id:
            location = self.extractor.get_citation_location(
                citing_xml, ref_id, citation.get("instance_id", 1)
            )
        
        if not location:
            # If no location found, use section from citation context
            self.logger.warning(f"Could not find detailed location for citation, using section from context")
            location = {
                'section': citation.get('section', 'Unknown'),
                'paragraph_number': 0
            }
        
        # Get reference paper metadata for relationship matching
        ref_id = citation['target_article_id']
        ref_xml = cached_xml(self.samples_dir, ref_id)
        
        shared_authors = []
        shared_affiliations = []
        is_self_citation = False
        is_same_institution = False
        
        if ref_xml:
            ref_authors = self.extractor.extract_authors_with_affiliations(ref_xml)
            
            # Check relationships
            is_self_citation, shared_authors = self.matcher.is_self_citation(
                citing_metadata['authors'],
                ref_authors
            )
            
            is_same_institution, shared_affiliations = self.matcher.is_same_institution(
                citing_metadata['authors'],
                ref_authors
            )
        
        # Combine all enriched data
        enriched = {
            **citation,
            **location,
            'full_paragraph': location.get('full_paragraph') or citation.get('context_text', ''),
            'surrounding_context': location.get('surrounding_context') or citation.get('context_text', ''),
            'shared_authors': shared_authors,
            'shared_affiliations': shared_affiliations,
            'is_self_citation': is_self_citation,
            'is_same_institution': is_same_institution,
        }
        
        return enriched
    
    def close(self):
        """Close connections."""
        logging.getLogger('elife_graph_builder').removeHandler(self._file_handler)
        self._file_handler.close()
        self.citation_analyzer.client.close()
        self.impact_synthesizer.client.close()
        self.neo4j.close()
