"""Shared fixtures from the repository's synthetic JATS example."""

from pathlib import Path

import pytest

from elife_graph_builder.matchers.elife_matcher import ELifeRegistry
from elife_graph_builder.parsers.jats_parser import JATSParser


@pytest.fixture(scope="session")
def sample_xml_path():
    return Path(__file__).parent / "fixtures" / "sample_article.xml"


@pytest.fixture(scope="session")
def sample_article_xml(sample_xml_path):
    return sample_xml_path.read_text(encoding="utf-8")


@pytest.fixture
def parsed_sample(sample_xml_path):
    # Matching mutates references, so each test needs a fresh parse.
    article = JATSParser().parse_file(sample_xml_path)
    assert article is not None
    return article


@pytest.fixture
def sample_metadata(parsed_sample):
    return parsed_sample[0]


@pytest.fixture
def sample_references(parsed_sample):
    return parsed_sample[1]


@pytest.fixture
def sample_citation_anchors(parsed_sample):
    return parsed_sample[2]


@pytest.fixture
def elife_registry(sample_metadata):
    registry = ELifeRegistry()
    for identifier in ("11111", "22222"):
        registry.add_article(
            sample_metadata.model_copy(
                update={"article_id": identifier, "doi": f"10.7554/eLife.{identifier}"}
            )
        )
    return registry
