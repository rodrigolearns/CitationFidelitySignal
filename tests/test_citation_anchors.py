"""Preserve the specific claim under review from JATS to impact assessment."""

import pytest

from elife_graph_builder.extractors.context_extractor import CitationContextExtractor
from elife_graph_builder.prompts.phase_a_citation_analysis_prompt import format_phase_a_prompt


def test_repeated_labels_in_one_paragraph_use_their_own_xml_anchors():
    xml = """
        <article><body><sec><title>Results</title><p>
          The effect increased (<xref ref-type="bibr" rid="bib1">Wood, 2019</xref>).
          The controls remained unchanged. We sampled again.
          The effect reversed (<italic><xref ref-type="bibr" rid="bib1">Wood, 2019</xref></italic>).
          The change persisted.
        </p></sec></body></article>
    """
    first, second = CitationContextExtractor().extract_contexts(xml, "1", "2", "bib1")
    assert [first.instance_id, second.instance_id] == [1, 2]
    assert first.citation_sentence == "The effect increased (Wood, 2019)."
    assert second.citation_sentence == "The effect reversed (Wood, 2019)."
    assert second.sentence_before_1 == "We sampled again."
    assert second.sentence_after_1 == "The change persisted."
    assert first.citation_sentence not in second.context_text
    assert "\x00" not in first.context_text + second.context_text


def test_inline_markup_and_punctuation_inside_citation_label():
    xml = """
        <article><body><p>Another paper by Wood et al. 2019 was cited earlier.
        The claim refers to <xref ref-type="bibr" rid="bib2">Wood <italic>et al.</italic>
        2019</xref> here.</p></body></article>
    """
    (context,) = CitationContextExtractor().extract_contexts(xml, "1", "2", "bib2")
    assert context.in_text_citation == "Wood et al. 2019"
    assert context.citation_sentence == "The claim refers to Wood et al. 2019 here."


@pytest.mark.parametrize("legacy", [False, True])
def test_phase_a_preserves_claim_after_long_section_and_paragraph(legacy):
    sentence = "The change occurred only in spring (Wood, 2019)."
    paragraph = "Background. " * 120 + "Immediately before. " + sentence + " Immediately after."
    citation = {
        "target_article_id": "2",
        "full_paragraph": paragraph,
        "surrounding_context": "Prior work. " * 100 + paragraph + " More details." * 100,
        "context_text": sentence,
    }
    if not legacy:
        citation["citation_sentence"] = sentence
    _, prompt = format_phase_a_prompt(
        {"sections": {"Results": "Other results. " * 500 + paragraph}}, [citation], {}
    )
    assert f"**Citing passage for this reference:**\n{sentence}" in prompt
    assert f"Immediately before. {sentence} Immediately after." in prompt
