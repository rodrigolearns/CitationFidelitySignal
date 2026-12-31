# Run Citation Fidelity Signal locally

[Open the project overview](../README.md) · [Browse the workflows](../scripts) · [Inspect the configuration](../env.example)

For the illustrative review, download [explorer.html](explorer.html) and open it in a browser. Everything it uses is inside the file. The rest of this guide builds a separate research graph from public eLife articles.

## Choose a stopping point

| What you want to do | What you need |
| --- | --- |
| Review the examples and inspect the archived run | A browser |
| Parse and match the bundled XML locally | Python 3.11 or newer |
| Build a graph and retrieve candidate passages | Python, Docker Compose, internet access for public XML and model weights |
| Explore that graph in a browser | Add Node.js 22.12+ and npm |
| Request model judgments and impact reports | Add a provider key. Requests can incur charges. |

The examples below use Python 3.12 and a POSIX shell. Run commands from the repository root with the virtual environment active.

## 1. Install the research tools

```bash
git clone https://github.com/rodrigolearns/CitationFidelitySignal.git
cd CitationFidelitySignal
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m pytest
```

This editable install includes the backend, semantic retrieval, tests and development tools. For a smaller environment that skips PyTorch and cannot run semantic retrieval, install `python -m pip install -e '.[test,web]'` instead. Both paths support the default tests, which use [a synthetic JATS article](../tests/fixtures/sample_article.xml) and local doubles for databases and providers.

To inspect the sample without a model or database, run this from the same directory.

```bash
python - <<'PY'
from pathlib import Path
from elife_graph_builder.parsers.jats_parser import JATSParser
from elife_graph_builder.matchers.elife_matcher import ELifeMatcher, ELifeRegistry

article, references, anchors = JATSParser().parse_file(Path("tests/fixtures/sample_article.xml"))
edges = ELifeMatcher(ELifeRegistry()).match_citations(article, references, anchors)
for edge in edges:
    print(edge.reference_id, edge.target_article_id, edge.citation_count, sorted(edge.sections))
PY
```

You should see two lines. The first reports two mentions of `bib1` in Introduction and Results. The second reports one mention of `bib2` in Introduction. Each line represents a reference edge. Its count is the number of in-text mentions.

## 2. Start a local graph

```bash
cp -n env.example .env
```

Edit `.env` and set `NEO4J_PASSWORD` to a new local password of at least eight characters. For an existing Neo4j data directory, supply its current password. Changing this variable does not reset an initialized database. Leave both API keys empty for now.

```bash
docker compose up -d --wait
docker compose ps
```

Compose binds Neo4j to loopback. The [Neo4j browser](http://localhost:7474) uses the username `neo4j` and your local password. Existing shell variables take precedence over `.env`, so check for overrides if the driver cannot connect. The graph lives under `data/neo4j`. Use `docker compose down` when you finish. The files remain for your next session.

## 3. Build and inspect a small graph without a provider key

```bash
python scripts/1_graph_construction.py --limit 3 --batch-size 2
python scripts/show_status.py
python scripts/1_retrieve_evidence.py --limit 4
python scripts/4_quality_analytics.py
```

Workflow 1 first requests public article metadata from eLife and XML from the [eLife archive](https://github.com/elifesciences/elife-article-xml). The limit counts source articles scanned, including articles without matching references. References can add more nodes. The next run resumes from `data/progress.json`. A tiny batch may contain no eLife-to-eLife edges. In that case run construction again, then repeat retrieval.

Retrieval requires cached XML for both articles. The first run downloads [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). BM25 selects candidate paragraphs and MiniLM ranks them. The pipeline can relax its similarity cutoff to find more candidates. Inspect the passages before interpreting them. Empty evidence does not establish a contradiction.

Workflow 4 writes a local snapshot to `data/analysis/pipeline_stats.json`. Use `--output data/analysis/another-run.json` to keep distinct reports. It is normal to see no judgments before screening. The archived run in this repository is separate from the local graph.

## 4. Open the live viewer

Start the backend from the active Python environment.

```bash
./web_interface/start_backend.sh
```

In a second terminal at the repository root, start the frontend. The script runs `npm ci` on first use.

```bash
./web_interface/start_frontend.sh
```

Open [Local graph](http://localhost:3000/graph) for your data. The [review examples](http://localhost:3000/) stay separate. Check [API health](http://127.0.0.1:8000/api/health) or the [interactive API docs](http://127.0.0.1:8000/docs) if the graph is unavailable. Keep both services local. Reviewer notes and model results are stored in Neo4j.

## 5. Optional paid workflows

**The commands in this section send paper text to the configured provider and can incur charges.** Check the provider's data terms, pricing and budget controls before using them. Use only material you are authorized to send. One edge can contain multiple contexts, so a batch of one can make multiple requests. Retries and reasoning can add tokens. The commands below illustrate separate steps, not a budget cap.

| `.env` setting | Required key | Default model |
| --- | --- | --- |
| `LLM_PROVIDER=deepseek` (default) | `DEEPSEEK_API_KEY` | `DEEPSEEK_MODEL=deepseek-flash` |
| `LLM_PROVIDER=openai` | `OPENAI_API_KEY` | `OPENAI_MODEL=gpt-4o-mini` |

Configure only the chosen provider. The same model setting is used throughout. DeepSeek thinking is disabled for screening and enabled for verification and synthesis. Choose a compatible chat model with JSON support if you override a model. See [DeepSeek's API guide](https://api-docs.deepseek.com/) and the [OpenAI API reference](https://platform.openai.com/docs/api-reference/chat). Restart the backend after editing `.env`.

### Screen, verify and report

Run one command at a time and inspect the result before continuing.

```bash
python scripts/2_rapid_screening.py --batch-size 1
python scripts/3_deep_verification.py --batch-size 1
python scripts/4_quality_analytics.py
```

- **Workflow 2** sends up to three candidate passages per context. A rerun retries failed contexts on incomplete edges, preserving successful labels. Edges without evidence are excluded.
- **Workflow 3** rechecks flagged contexts with expanded evidence. Both serial and parallel paths retry unresolved checks. Failed or skipped checks carry no second-pass verdict. A successful retry keeps prior failure history. `VERIFICATION_MAX_TOKENS` defaults to 4,096. A truncated judgment is unresolved. The serial command also writes a report.
- **Workflow 4** summarizes the current graph without contacting a provider. The revision rate is corrected assessments divided by completed second passes. It measures changes between model decisions. Independent accuracy requires external labels.

For larger queues, the parallel alternatives to workflows 2 and 3 accept `--batch-size`, `--citation-workers` and `--context-workers`. Set both worker counts explicitly. The default 50 × 3 can allow up to 150 concurrent requests. Workflow 3 also accepts `--all`, which removes the batch limit. Keep XML cleanup disabled if you need retries, paper reports or reproducible inspection.

### Assess a paper

Workflow 5 groups flags for contradiction, lack of substantiation, oversimplification and misquotation. Completed second passes supersede first-pass labels. Failed and skipped second passes are excluded. Review summaries are model interpretations and should be checked against the original papers.

Preview the current queue with **no model calls**.

```bash
python scripts/5_impact_assessment_top10.py --dry-run
```

To run an assessment, substitute a citing paper's numeric eLife ID from your graph for `ARTICLE_ID`. Choose one of these provider-backed paths.

| Command | Scope |
| --- | --- |
| `python scripts/5_impact_assessment.py ARTICLE_ID` | Assess flagged citation contexts in groups of up to three, then synthesize a report. Requires cached XML for the citing paper and each flagged reference. |
| `python scripts/neo_workflow5_test.py ARTICLE_ID` | Group assessed contexts by reference, analyze the available source excerpts, then synthesize. This historical filename runs a real provider request. |
| `python scripts/5_impact_assessment_top10.py --limit 2 --workers 1` | Process up to two unassessed papers with at least two flagged contexts each. Without overrides this selects up to ten papers with five workers. |
| `python scripts/run_workflow5_parallel.py --dry-run` | Preview the alternative queue of up to two papers with at least five flags. Removing `--dry-run` starts provider requests. |

The live API also requires explicit confirmation for provider-backed impact analysis. Normal browsing and saving a review do not request judgments.

## Verification and local files

```bash
python -m pytest
python -m pytest -m integration tests/test_semantic_retriever.py
python -m compileall -q elife_graph_builder scripts web_interface/backend
```

The semantic tests require the full install and download the public model on first use. Set `HF_HUB_OFFLINE=1` to require cached weights. For local graph integration tests, configure `CFS_TEST_NEO4J_URI` and `CFS_TEST_NEO4J_PASSWORD` for a **disposable** database, then run `python -m pytest -m integration`.

Keep `.env`, `data/`, `logs/`, model caches and personal review exports out of version control. The local reset utilities in `scripts/clear_*.py` are destructive and unnecessary for this guide.
