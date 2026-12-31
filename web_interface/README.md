# Citation review workspace

[Project overview](../README.md) · [Single-file explorer](../docs/explorer.html) · [Research setup](../docs/setup.md)

The React viewer opens on a blind reading exercise. The live research views use FastAPI and the same Neo4j database as the Python workflows.

| View | Data source | Where changes go |
| --- | --- | --- |
| Review | [Five fictional examples](frontend/src/examples.js) | In-memory session, cleared on reload |
| Run data | [January 2026 summary](../backups/run_1_baseline_20260115_224903/results/pipeline_stats.json) | Read-only |
| Method | Explanation of the five research workflows | Read-only |
| Local graph | Your configured Neo4j instance | Reviewer labels, notes, reviewed status and requested impact reports in Neo4j |

## Start the viewer

From the repository root, run `./web_interface/start_frontend.sh` with Node.js 22.12+ and open [localhost:3000](http://localhost:3000). The script runs `npm ci` if Vite is missing. For the live graph, follow [the setup guide](../docs/setup.md), then start `./web_interface/start_backend.sh` in another terminal. Use Ctrl+C in each terminal to stop.

The examples do not contact the backend. The download omits the local graph routes and bundles both fonts, icons, example data and archived counts. Its external links open only when selected.

## Review a graph

1. Open [Local graph](http://localhost:3000/graph). Search by paper title, DOI or eLife ID. Combine first-pass categories with second-pass or reviewer status.
2. Select a citation to inspect all its contexts. The first-pass filter uses the first mention. Each expanded passage shows its retrieval score. Older graphs may store section-weighted scores above one. Similarity does not measure scientific support.
3. Choose a reviewer label and **Save review** to persist the label and note together. **No override** clears the human label. Mark the citation **Reviewed** in the list when all mentions are complete. Human notes do not change the stored model judgment.
4. Open **Flagged papers** to inspect papers with at least two flagged contexts. Choose **By citation** or **By reference** for saved reports. Both views work without a provider key. A new analysis requires confirmation, may cost money and replaces the previous report of that type. Keep the tab open while it runs.

**Check failed** and **Skipped** are unresolved second passes. An edge can contain both successful and failed checks. See [the review rules](../elife_graph_builder/verification.py) for how mixed results and older graph data are interpreted.

## Rebuild the download and screenshots

The checked-in images come from Chromium rendering the same standalone file a visitor downloads. No local graph, environment file or model output is included in the capture.

```bash
cd web_interface/frontend
npm ci
npx playwright install chromium --only-shell
npm run build
npm run offline
npm test
npm run screenshots
```

`npm run build` creates the full app in `dist/`. `npm run offline` writes [explorer.html](../docs/explorer.html) with the runtime and font licenses included. Browser checks cover the offline file, responsive layouts, automated accessibility checks, local API failures, review persistence requests and the paid-operation confirmation. All API calls in the browser suite are intercepted.

## Local API

[Health check](http://127.0.0.1:8000/api/health) · [Interactive API documentation](http://127.0.0.1:8000/docs) · [Route definitions](backend/main.py)

Keep the API on loopback. It is designed for one local reviewer and has no user authentication. The viewer connects to `127.0.0.1:8000`. Use the default viewer port 3000 or preview port 4173.

- Citation endpoints take a source and target ID. Include `reference_id` when available. Ambiguous writes return HTTP 409.
- Save a context with `PUT /api/citations/{source_id}/{target_id}/review?instance_id=1&reference_id=bib1` and a JSON body containing `classification` and `comment`. The original single-field endpoints remain available.
- Provider-backed POST requests require the `X-Confirm-Provider-Use` header and a configured provider. Never put API keys in the frontend.
