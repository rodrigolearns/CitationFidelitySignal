<h1 align="center">Citation Fidelity Signal</h1>
<p align="center"><strong>Does the paper actually say that?</strong><br>
Read a scientific claim alongside its source, then compare your judgment with a model’s.</p>
<p align="center">
  <a href="docs/explorer.html"><strong>Try five examples offline</strong></a> &nbsp;·&nbsp;
  <a href="#try-one-here">Try one here</a> &nbsp;·&nbsp;
  <a href="#inside-the-elife-run">Explore the eLife run</a> &nbsp;·&nbsp;
  <a href="docs/setup.md">Build a local graph</a>
</p>

[![The review workspace compares a claim about sleep and memory with the study’s age-specific finding. Highlighted phrases make the missing qualification visible.](docs/review.png)](docs/explorer.html)

**Open the [single-file explorer](docs/explorer.html)**, choose **Download raw file** on GitHub, then open the saved HTML in a browser. It works offline without an account, API key, database or installation. The five examples use fictional papers, excerpts and model reviews. The **Run data** tab reads a separate, real [archived summary](backups/run_1_baseline_20260115_224903/results/pipeline_stats.json).

## Try one here

A paper can cite a method without borrowing a result. In this fictional example, what does the citing paper need from Patel and colleagues?

| Citing claim · Methods | Source evidence · Methods |
| --- | --- |
| We estimated migration speed using **the tracking procedure** described by Patel et al. (2019). | We **linked centroids across consecutive frames** and divided each displacement by the time between images to obtain cell speed. |

<details>
<summary><strong>Reveal the model’s assessment and a reviewer’s objection</strong></summary>

The simulated model marked the claim **unsupported** twice. It looked for a migration speed measured in the same cells.

The citation credits a procedure. The source describes exactly how to calculate speed. That supports the claim even if the original study used a different cell line. A second pass can repeat the first model’s mistake.

[See this review on a phone](docs/mobile.png) · [Read the five cases](web_interface/frontend/src/examples.js)

</details>

## From a citation to its evidence

Citation Fidelity Signal is a research prototype for **eLife papers citing other eLife papers**. It follows references in structured article XML and keeps the individual passages behind each link. A methods citation and a claim in the discussion can point to the same paper and need different evidence.

| Stage | What happens | Inspect |
| --- | --- | --- |
| **01 · Build** | Match eLife references, extract each in-text mention and store the link in Neo4j. Rank candidate paragraphs with BM25 and MiniLM embeddings. | [Graph](elife_graph_builder/graph_construction.py) · [Retrieval](elife_graph_builder/retrievers/hybrid_retriever.py) |
| **02 · Screen** | A model reads the citing passage and retrieved evidence. It records the citation’s purpose, a category and its reasoning. | [Classifier](elife_graph_builder/classifiers/llm_classifier.py) |
| **03 · Recheck** | For selected flags, retrieve the abstract and up to 15 passages. A second pass can keep or change the label. | [Verification](elife_graph_builder/deep_verification.py) |
| **04 · Count** | Summarize completed judgments, failures, skips and outstanding checks by context. | [Report](scripts/analyze_pipeline_stats.py) |
| **05 · Review** | Inspect the paper by citation or by reference. Compare the passages, save a human label and record notes separately from model output. | [Impact analysis](elife_graph_builder/impact_assessment.py) · [Viewer](web_interface/README.md) |

A timeout, malformed JSON or missing determination produces **Check failed**. The first-pass label stays visible. Repeating verification retries unresolved contexts and preserves failed attempts. A successful retry contributes one judgment to the current report. [Follow the retry tests](tests/test_deep_verification.py).

## Inside the eLife run

[![January archive. Two charts separate changes between model passes from final citation labels.](docs/run.png)](backups/run_1_baseline_20260115_224903/results/pipeline_stats.json)

The [January 2026 snapshot](backups/run_1_baseline_20260115_224903/results/pipeline_stats.json) contains **2,100 articles**, **1,692 citation links** and **4,326 in-text contexts**. First-pass categories account for 4,314 contexts. Selected cases went to a second pass.

| Question | Saved field | Count |
| --- | --- | ---: |
| Did the model revise its assessment? | `determination_distribution.CORRECTED` | 248 / 765 (32.4%) |
| Did it keep its assessment? | `determination_distribution.CONFIRMED` | 517 / 765 (67.6%) |
| Did it ultimately assign support? | `second_round_categories.SUPPORT` | 172 / 765 (22.5%) |

**A revision can still be a flag.** Changing “contradicts” to “oversimplifies” counts as a revision. The saved totals do not show how many revised cases ended in support.

This archive predates separate failure accounting. Some failed requests could have been stored as confirmations, and the aggregate cannot tell us how often that happened. The file contains no independent human labels. These numbers describe model behavior on a selected subset. They cannot establish accuracy, a false-positive rate or the prevalence of misleading citations.

## Run it locally

**For the viewer** use Node.js 22.12+ and npm. The example workspace is the default route.

```bash
git clone https://github.com/rodrigolearns/CitationFidelitySignal.git
cd CitationFidelitySignal
./web_interface/start_frontend.sh
```

Open [localhost:3000](http://localhost:3000). Select either paper’s byline for more context, turn highlights off for a blind reading, or reveal the review without choosing. Your example choices stay in memory until reload.

**For your own research graph** follow the [full setup guide](docs/setup.md). Python, Docker Compose and public downloads are enough to build a small graph and inspect retrieved evidence in the browser. Model screening, second-pass checks and impact reports send paper text to a provider and can incur charges. The default is DeepSeek. OpenAI is an explicit [configuration option](env.example).

<details>
<summary><strong>Development and verification</strong></summary>

From the repository root, with a Python 3.12 virtual environment active, run the lightweight suite.

```bash
python -m pip install -e '.[test,web]'
python -m pytest
```

Build both viewer variants and run the Chromium tests.

```bash
cd web_interface/frontend
npm ci
npx playwright install chromium --only-shell
npm run build
npm run offline
npm test
```

[Continuous integration](.github/workflows/checks.yml) runs without provider keys. It checks the Python entry points, the viewer and the downloadable file. [Integration instructions](docs/setup.md#verification-and-local-files) cover the real embedding model and a disposable Neo4j instance. [Screenshot instructions](web_interface/README.md#rebuild-the-download-and-screenshots) reproduce the images on this page.

</details>

## What would establish accuracy?

Start with a held-out sample of both flagged and unflagged contexts. Have reviewers identify the decisive source passage and judge the claim before seeing any model output. Measure how often retrieval finds that passage, then compare model labels with the independent judgments. Record missing evidence and reviewer disagreements separately.

Until then, use the tool to find passages worth reading. A missing passage can reflect an unmatched reference, an incomplete XML file or a retrieval miss. Check the original papers before drawing conclusions about the research or its authors.
