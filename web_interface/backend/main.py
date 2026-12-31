"""Loopback-only API for exploring and reviewing a local citation graph."""

import sys
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Annotated

# Preserve 'python main.py' for checkouts using the original viewer instructions.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel

from elife_graph_builder.config import Config
from elife_graph_builder.utils.xml_cache import cached_xml
from web_interface.backend.neo4j_client import (
    InvalidContexts,
    Neo4jClient,
    ReviewConflict,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with closing(Neo4jClient()) as client:
        app.state.graph = client
        yield


app = FastAPI(
    title="Citation Fidelity Signal",
    description="Inspect retrieved evidence and record a manual review on your local graph.",
    version="1.1.0",
    lifespan=lifespan,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        f"http://{host}:{port}"
        for host in ("localhost", "127.0.0.1")
        for port in (3000, 3001, 5173, 4173)
    ],
    allow_methods=["GET", "PUT", "POST"],
    allow_headers=["Content-Type", "X-Confirm-Provider-Use"],
)


def get_graph(request: Request) -> Neo4jClient:
    return request.app.state.graph


Graph = Annotated[Neo4jClient, Depends(get_graph)]


@app.exception_handler(DriverError)
@app.exception_handler(Neo4jError)
async def graph_unavailable(request, exc):
    return JSONResponse(
        status_code=503,
        content={"detail": "Could not query Neo4j. Check the database and NEO4J settings in .env."},
    )


@app.exception_handler(ReviewConflict)
async def review_conflict(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(InvalidContexts)
async def invalid_contexts(request, exc):
    return JSONResponse(
        status_code=422, content={"detail": "Could not read the stored citation contexts."}
    )


@app.get("/")
def root():
    return {"message": app.title, "docs": "/docs"}


def provider_configured() -> bool:
    return bool(
        {
            "deepseek": Config.DEEPSEEK_API_KEY,
            "openai": Config.OPENAI_API_KEY,
        }.get(Config.LLM_PROVIDER)
    )


@app.get("/api/health")
def health(graph: Graph):
    """Check graph connectivity without contacting a model provider."""
    graph.check_connection()
    return {
        "status": "ok",
        "provider": Config.LLM_PROVIDER,
        "provider_configured": provider_configured(),
    }


@app.get("/api/stats")
def get_stats(graph: Graph):
    return graph.get_stats()


@app.get("/api/citations")
def get_citations(graph: Graph):
    citations = graph.get_qualified_citations()
    return {"count": len(citations), "citations": citations}


@app.get("/api/citations/{source_id}/{target_id}")
def get_citation_detail(
    graph: Graph, source_id: str, target_id: str, reference_id: str | None = None
):
    citation = graph.get_citation_detail(source_id, target_id, reference_id)
    if not citation:
        raise HTTPException(404, "Citation not found")
    return citation


@app.get("/api/problematic-papers")
def get_problematic_papers(graph: Graph):
    """Papers with at least two flagged citation contexts, for human review."""
    return graph.get_problematic_papers()


@app.get("/api/problematic-paper/{article_id}")
def get_problematic_paper_detail(graph: Graph, article_id: str):
    paper = graph.get_problematic_paper_detail(article_id)
    if not paper:
        raise HTTPException(404, "Paper not found")
    return paper


def require_provider_confirmation(
    article_id: str, x_confirm_provider_use: Annotated[str | None, Header()] = None
):
    """Never start a billable operation as a side effect of viewing a paper."""
    if x_confirm_provider_use != "true":
        raise HTTPException(403, "Confirm paid provider use with X-Confirm-Provider-Use: true.")
    if not article_id.isascii() or not article_id.isdigit():
        raise HTTPException(422, "Expected a numeric eLife article ID.")
    if not provider_configured():
        raise HTTPException(
            503, "Configure LLM_PROVIDER and its API key in .env, then restart the API."
        )


def article_xml(article_id: str) -> Path:
    path = cached_xml(Config.SAMPLES_DIR, article_id)
    if not path:
        from elife_graph_builder.data_ingestion.fetcher import ELifeFetcher

        fetcher = ELifeFetcher(Config.SAMPLES_DIR)
        with closing(fetcher.session):
            path = fetcher.download_article_xml(article_id)
    if not path:
        raise HTTPException(404, "Citing article XML unavailable. Check data/samples.")
    return path


@app.post(
    "/api/problematic-paper/{article_id}/analyze",
    dependencies=[Depends(require_provider_confirmation)],
)
def analyze_problematic_paper(graph: Graph, article_id: str):
    """Run a paid citation-level impact assessment using the configured provider."""
    from elife_graph_builder.impact_assessment import ImpactAssessmentWorkflow

    paper = get_problematic_paper_detail(graph, article_id)
    if not paper["problematic_citations"]:
        raise HTTPException(422, "No flagged contexts available to analyze.")
    article_xml(article_id)
    try:
        with closing(ImpactAssessmentWorkflow()) as pipeline:
            analysis = pipeline.analyze_paper(article_id).model_dump(mode="json")
    except Exception as error:
        # Provider exception text can include credentials or submitted passages.
        raise HTTPException(
            502, "Impact analysis failed. Check source XML and provider settings."
        ) from error
    return {
        "success": True,
        "article_id": article_id,
        "classification": analysis["overall_classification"],
        "analysis": analysis,
    }


@app.post(
    "/api/problematic-paper/{article_id}/neo-analyze",
    dependencies=[Depends(require_provider_confirmation)],
)
def neo_analyze_problematic_paper(graph: Graph, article_id: str):
    """Run a paid reference-centric assessment using the configured provider."""
    from elife_graph_builder.analyzers.neo_impact_analyzer import NeoImpactAnalyzer

    contexts = graph.get_analysis_contexts(article_id)
    if not contexts:
        raise HTTPException(422, "No assessed contexts available to analyze.")
    xml_path = article_xml(article_id)
    try:
        analyzer = NeoImpactAnalyzer()
        with closing(analyzer.client):
            analysis = analyzer.run_neo_analysis(article_id, xml_path, contexts)
    except FileNotFoundError as error:
        raise HTTPException(422, "Missing reference XML. Check data/samples.") from error
    except Exception as error:
        raise HTTPException(
            502, "Reference analysis failed. Check source XML and provider settings."
        ) from error
    if not graph.save_neo_impact_analysis(article_id, analysis):
        raise HTTPException(404, "Paper not found while saving analysis")
    return {
        "success": True,
        "article_id": article_id,
        "classification": analysis["synthesis"]["overall_classification"],
        "analysis": analysis,
    }


class ReviewerNotes(BaseModel):
    notes: str


class Comment(BaseModel):
    comment: str


class Review(Comment):
    classification: str


@app.put("/api/citations/{source_id}/{target_id}/review")
def save_review(
    graph: Graph, source_id: str, target_id: str, instance_id: int,
    body: Review, reference_id: str | None = None,
):
    if not graph.save_review(
        source_id, target_id, instance_id, body.classification, body.comment, reference_id
    ):
        raise HTTPException(404, "Citation context not found")
    return {"success": True}


@app.put("/api/problematic-paper/{article_id}/neo-notes")
def update_neo_reviewer_notes(graph: Graph, article_id: str, notes: ReviewerNotes):
    if not graph.update_neo_reviewer_notes(article_id, notes.notes):
        raise HTTPException(404, "Paper not found")
    return {"success": True}


@app.put("/api/citations/{source_id}/{target_id}/review-status")
def update_review_status(
    graph: Graph, source_id: str, target_id: str, reviewed: bool, reference_id: str | None = None
):
    if not graph.update_review_status(source_id, target_id, reviewed, reference_id):
        raise HTTPException(404, "Citation not found")
    return {"success": True, "reviewed": reviewed}


@app.put("/api/citations/{source_id}/{target_id}/classification")
def update_user_classification(
    graph: Graph,
    source_id: str,
    target_id: str,
    instance_id: int,
    classification: str,
    reference_id: str | None = None,
):
    if not graph.update_user_classification(
        source_id, target_id, instance_id, classification, reference_id
    ):
        raise HTTPException(404, "Citation context not found")
    return {"success": True, "classification": classification}


@app.put("/api/citations/{source_id}/{target_id}/comment")
def update_user_comment(
    graph: Graph,
    source_id: str,
    target_id: str,
    instance_id: int,
    body: Comment | None = None,
    comment: str | None = None,
    reference_id: str | None = None,
):
    """Send comments in the JSON body. Legacy clients may pass a query parameter."""
    if body is not None:
        comment = body.comment
    if comment is None:
        raise HTTPException(422, "Missing comment")
    if not graph.update_user_comment(source_id, target_id, instance_id, comment, reference_id):
        raise HTTPException(404, "Citation context not found")
    return {"success": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)
