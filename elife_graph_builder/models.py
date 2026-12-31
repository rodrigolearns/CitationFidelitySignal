"""Data models for eLife citation graph."""

import uuid
from datetime import datetime
from typing import Dict, List, Literal, Optional, Set

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ArticleMetadata(BaseModel):
    """Metadata for an eLife article."""
    
    article_id: str
    doi: str
    title: str
    publication_year: int
    publication_date: Optional[datetime] = None
    version: Optional[str] = None
    authors: List[str] = Field(default_factory=list)
    abstract: Optional[str] = None
    xml_file_path: str
    
    @field_validator('doi')
    def validate_doi(cls, v):
        """Ensure DOI is properly formatted."""
        if not v.startswith('10.'):
            raise ValueError(f'Invalid DOI format: {v}')
        return v.strip()
    
    @field_validator('article_id', 'doi')
    def strip_whitespace(cls, v):
        """Strip whitespace from string fields."""
        return v.strip() if isinstance(v, str) else v


class Reference(BaseModel):
    """A reference from the bibliography."""
    
    ref_id: str  # The ID from <ref id="...">
    doi: Optional[str] = None
    journal: Optional[str] = None
    title: Optional[str] = None
    authors: List[str] = Field(default_factory=list)
    year: Optional[int] = None
    is_elife: bool = False  # Computed: whether this references an eLife paper
    target_article_id: Optional[str] = None  # If eLife paper, the article ID
    
    @field_validator('doi')
    def normalize_doi(cls, v):
        """Normalize DOI format."""
        if v is None:
            return None
        # Remove common prefixes
        v = v.strip()
        for prefix in ['https://doi.org/', 'http://doi.org/', 'doi:', 'DOI:']:
            if v.startswith(prefix):
                v = v[len(prefix):]
        return v.strip()


class CitationAnchor(BaseModel):
    """An in-text citation location."""
    
    anchor_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_article_id: str
    reference_id: str  # The rid attribute from <xref>
    section: Optional[str] = None
    paragraph_text: str
    sentence_text: Optional[str] = None
    char_offset_start: int = 0
    char_offset_end: int = 0
    xml_path: Optional[str] = None
    context_before: str = ""
    context_after: str = ""


class CitationEdge(BaseModel):
    """A citation edge between two articles."""
    
    source_article_id: str
    target_article_id: str
    source_doi: str
    target_doi: str
    reference_id: str  # The ref_id from bibliography
    citation_anchors: List[CitationAnchor] = Field(default_factory=list)
    citation_count: int = 0
    sections: Set[str] = Field(default_factory=set)
    
    model_config = ConfigDict(validate_assignment=True)


class ProcessedArticle(BaseModel):
    """Complete processed article with all citation data."""
    
    metadata: ArticleMetadata
    references: List[Reference]
    citation_anchors: List[CitationAnchor]
    elife_citations: List[CitationEdge] = Field(default_factory=list)
    
    @property
    def elife_reference_count(self) -> int:
        """Count of references to eLife papers."""
        return sum(1 for ref in self.references if ref.is_elife)
    
    @property
    def total_reference_count(self) -> int:
        """Total reference count."""
        return len(self.references)


class ParsingError(BaseModel):
    """Record of a parsing error."""
    
    article_id: Optional[str] = None
    file_path: str
    error_type: str
    error_message: str
    timestamp: datetime = Field(default_factory=datetime.now)


class EvidenceSegment(BaseModel):
    """A relevant passage from a reference article."""
    
    section: str  # Section where evidence was found (e.g., "Results")
    text: str  # The actual text of the evidence passage
    similarity_score: float  # Semantic similarity score (0-1)
    retrieval_method: str = "hybrid"  # How it was retrieved (bm25, semantic, hybrid)
    paragraph_index: Optional[int] = None  # Position in article


class EnhancedEvidenceSegment(BaseModel):
    """Enhanced evidence segment for second-round classification with more context."""
    
    section: str  # Section where evidence was found (e.g., "Methods", "Results")
    section_title: Optional[str] = None  # Actual section heading if available
    text: str  # The actual text of the evidence passage
    paragraph_context: str  # Full paragraph containing the segment
    similarity_score: float  # Semantic similarity score (0-1)
    ranking_score: Optional[float] = None  # Section-weighted score, may exceed one
    retrieval_method: str = "hybrid"  # How it was retrieved
    paragraph_index: Optional[int] = None  # Position in article


class CitationContext(BaseModel):
    """A 4-sentence context window around an in-text citation."""
    
    instance_id: int  # Which instance of this citation (1st, 2nd, 3rd mention)
    source_article_id: str
    target_article_id: str
    ref_id: str  # Reference ID from bibliography
    section: str  # Section containing the citation
    in_text_citation: str = ""  # How the citation appears in text (e.g., "Smith et al., 2020")
    
    # The 4-sentence window
    sentence_before_2: str = ""  # 2nd sentence before citation
    sentence_before_1: str = ""  # 1st sentence before citation
    citation_sentence: str = ""  # Sentence containing the citation
    sentence_after_1: str = ""  # 1st sentence after citation
    
    # Full context as single string
    context_text: str = ""
    
    # Evidence from reference article
    evidence_segments: List[EvidenceSegment] = Field(default_factory=list)
    
    # First-round classification
    classification: Optional[dict] = None  # Stores CitationClassification as dict
    
    # Second-round classification (for suspicious citations)
    second_round: Optional[dict] = None  # Stores SecondRoundClassification as dict
    
    def __post_init__(self):
        """Build context_text from individual sentences."""
        if not self.context_text:
            parts = [
                self.sentence_before_2,
                self.sentence_before_1,
                self.citation_sentence,
                self.sentence_after_1
            ]
            self.context_text = " ".join(s for s in parts if s)


class CitationContextWithEvidence(BaseModel):
    """Complete citation qualification data ready for analysis."""
    
    source_doi: str
    target_doi: str
    ref_id: str
    contexts: List[CitationContext] = Field(default_factory=list)


class CitationClassification(BaseModel):
    """LLM classification of a citation context (first round)."""
    
    citation_type: str = "UNKNOWN"  # CONCEPTUAL, METHODOLOGICAL, BACKGROUND, ATTRIBUTION
    category: str  # SUPPORT, CONTRADICT, NOT_SUBSTANTIATE, etc.
    confidence: float  # 0.0-1.0
    justification: str  # LLM's reasoning (2-3 sentences)
    classified_at: Optional[str] = None  # ISO timestamp
    model_used: str = "gpt-4o-mini"
    tokens_used: Optional[int] = None
    evidence_count: int = 0  # Number of evidence segments used
    
    # User review fields
    manually_reviewed: bool = False
    user_classification: Optional[str] = None  # User's override
    user_comment: Optional[str] = None


class SecondRoundClassification(BaseModel):
    """Current verification attempt. Unresolved checks carry no verdict."""
    
    citation_type: str = "UNKNOWN"  # CONCEPTUAL, METHODOLOGICAL, BACKGROUND, ATTRIBUTION
    category: Optional[Literal[
        "SUPPORT", "CONTRADICT", "NOT_SUBSTANTIATE", "OVERSIMPLIFY",
        "IRRELEVANT", "MISQUOTE", "INDIRECT", "ETIQUETTE",
    ]]
    confidence: Optional[float] = Field(ge=0, le=1, strict=True)
    determination: Literal["CONFIRMED", "CORRECTED", "FAILED", "SKIPPED"]
    failure_history: List[Dict] = Field(default_factory=list)
    detailed_explanation: str = ""  # Eloquent 150-250 word explanation for researchers
    justification: str  # Technical reasoning (250+ words) for system debugging
    classified_at: Optional[str] = None  # ISO timestamp
    model_used: str = "gpt-4o"
    tokens_used: Optional[int] = None
    
    # User-friendly fields for Citation Detail page
    user_overview: str = ""  # 1 sentence verdict
    key_findings: List[str] = Field(default_factory=list)  # Bullet points of key evidence
    recommendation: Optional[Literal["ACCURATE", "NEEDS_REVIEW", "MISREPRESENTATION"]]
    
    # Evidence used
    evidence_count: int  # Number of evidence segments (typically 15)
    abstract_used: str  # The abstract text provided to LLM
    enhanced_evidence: List[EnhancedEvidenceSegment] = Field(default_factory=list)
    evidence_quality: Optional[Dict] = None  # Quality metrics for retrieved evidence
    
    # First round context
    first_round_category: str  # What the first round classified as
    first_round_confidence: float  # First round confidence score

    @model_validator(mode="after")
    def validate_verdict(self):
        labels = (self.category, self.confidence, self.recommendation)
        if self.determination in ("FAILED", "SKIPPED"):
            if any(value is not None for value in labels):
                raise ValueError("An unresolved check cannot carry a verdict")
        else:
            if None in labels or not self.justification.strip():
                raise ValueError("Incomplete judgment")
            if (self.determination == "CONFIRMED") != (self.category == self.first_round_category):
                raise ValueError("Determination does not match the category change")
        return self


# ============================================================================
# Workflow 5: Deep Impact Analysis Models
# ============================================================================

class AuthorInfo(BaseModel):
    """Author information with affiliations."""
    
    name: str
    affiliations: List[str] = Field(default_factory=list)
    is_corresponding: bool = False


class EnrichedCitationContext(BaseModel):
    """Enriched citation context for deep impact analysis."""
    
    citation_id: int
    target_article_id: str
    
    # Previous analysis (the "map")
    first_round: Dict  # CitationClassification as dict
    second_round: Optional[Dict] = None  # SecondRoundClassification as dict
    
    # Location intelligence
    section: str  # Introduction, Methods, Results, Discussion
    section_title: str
    paragraph_number: int
    full_paragraph: str
    surrounding_context: str  # 2 paragraphs before/after
    
    # Relationship intelligence
    shared_authors: List[str] = Field(default_factory=list)
    shared_affiliations: List[str] = Field(default_factory=list)
    is_self_citation: bool = False
    is_same_institution: bool = False
    citation_age_years: float = 0.0


class CitationAssessment(BaseModel):
    """Phase A output: Deep reading assessment of a single citation."""
    
    citation_id: int
    impact_assessment: str  # HIGH_IMPACT, MODERATE_IMPACT, LOW_IMPACT, FALSE_POSITIVE
    
    # Citation role
    citation_role: Dict  # type, claim, section, centrality, explanation
    
    # Citing paper analysis
    citing_paper_claim: Dict  # full_paragraph, specific_claim, section
    
    # Reference paper analysis
    reference_paper_evidence: Dict  # supportive_quotes, contradictory_quotes, summary
    
    # Validity impact analysis
    validity_impact: Dict  # affects_main_finding, dependence, explanation, centrality_test
    
    # Relationship notes
    relationship_context: Optional[Dict] = None  # is_self_citation, shared_affiliation, note


class ClaimImpact(BaseModel):
    """Impact of miscitations on a specific claim in the paper."""
    
    claim_text: str  # The actual claim from the paper
    section: str  # Where the claim appears
    paragraph_number: int
    
    # Citations supporting this claim
    supporting_citation_ids: List[int]
    problematic_citation_ids: List[int]
    
    # Impact assessment
    status: str  # UNDERMINED, WEAKENED, UNAFFECTED, INDEPENDENT
    explanation: str  # Why this status was assigned


class RelationshipPatterns(BaseModel):
    """Patterns in author and institutional relationships."""
    
    total_self_citations: int
    total_same_institution: int
    
    self_citation_details: List[Dict]  # Which citations, which authors
    institution_overlap_details: List[Dict]  # Which citations, which institutions
    
    potential_gaming_indicators: List[str] = Field(default_factory=list)


class CombinedImpactAnalysis(BaseModel):
    """Phase B output: Combined pattern analysis and impact report."""
    
    # Pattern Analysis (nested as per prompt)
    pattern_analysis: Dict  # Contains section_distribution, claim_impact_map, relationship_patterns, severity_assessment
    
    # Report
    overall_classification: str  # CRITICAL_CONCERN, MODERATE_CONCERN, MINOR_CONCERN, FALSE_ALARM
    executive_summary: str
    detailed_report: str  # Markdown formatted
    recommendations: Dict[str, str]  # {"for_reviewers": "...", "for_readers": "..."}


class ProblematicPaperAnalysis(BaseModel):
    """Complete analysis of a problematic paper."""
    
    article_id: str
    analysis_triggered_at: str  # ISO timestamp
    
    # Input data
    citing_paper_metadata: Dict  # title, authors, doi, etc.
    problematic_citations_count: int
    total_citations_count: int
    
    # Phase outputs
    phase_a_assessments: List[CitationAssessment] = Field(default_factory=list)
    phase_b_analysis: Optional[CombinedImpactAnalysis] = None
    
    # Final classification
    overall_classification: str  # CRITICAL/MODERATE/MINOR/FALSE_ALARM
    report_generated_at: Optional[str] = None
    
    # Caching
    model_used: str = "gpt-5.2"
    tokens_used_total: Optional[int] = None
    cost_usd: Optional[float] = None
