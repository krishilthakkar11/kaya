# Site Context - Kaya Track 02 test workbench

Home testing kit: open `http://127.0.0.1:8766/home-lab.html`. Four mock projects, printable labels, and 20 photo cases are included; see `dataset/home-lab/README.md`. Select **Check the equipment's location** for strict identity-and-room checks. Offline checks and missing photos are not reported as vision accuracy.

A local web interface and MCP server for checking deliveries and equipment locations against supplied project records, and retrieving sourced meeting decisions. This prototype is not connected to Kaya production systems.

## Open the interface

Double-click **Start Web.cmd**. Keep its terminal window open while testing. Your browser opens **http://127.0.0.1:8766**. Press Ctrl+C in that terminal to stop the server.

Or run from `C:\Users\krish\OneDrive\Desktop\kaya`:

```powershell
.\.venv\Scripts\python.exe web_app.py
```

For an occupied port, use `web_app.py --port 8770` and open the printed address. This is a loopback-only testing application, not a deployed site with production accounts.

## First tests

1. **Site checks:** choose a project and delivery case. Run verification and inspect PO, prior receipts, quantities due today, and confirmed observations. Click source references to view originals.
2. Switch to **Placement** to test storage versus installation, wrong locations, missing location evidence, and conflicts with meeting decisions.
3. **Decision memory:** play synthetic meeting audio or click a transcript timestamp. Search by asset and topic; example contexts demonstrate proposals, conflicts, explicit replacement, and missing evidence.
4. **Test data library:** inspect PDFs, project JSON, and site plans. Run the reserved workflow cases.
5. **Test your own evidence:** import a project JSON, edit observations, or use optional model-based photo extraction. Forms use the same service functions exposed through MCP.

The interface uses structured asset IDs and topics. It is not an unrestricted chatbot, and it does not join live meetings.

## Included data

| Input | Count |
| --- | ---: |
| Fictional projects / purchase orders | 6 |
| Scenarios | 126 |
| Development / reserved cases | 84 / 42 |
| Synthetic item images / site plans | 42 / 6 |
| PDF records | 24 |
| Synthetic meeting transcripts / WAV recordings | 18 / 18 |

`dataset/manifest.json` indexes all assets. Each project has linked PO lines, previous receipts, shipment expectations, asset tags, and separate storage/installation allocations. PDFs display the same facts. Meeting update contexts are isolated so one test cannot contaminate another. WAV durations determine transcript timestamps.

Delivery cases cover correct partial fulfillment, shortages in evidence, wrong models, duplicates, unreadable labels, visible damage flags, sealed contents, excess quantities, unit mismatches, and no evidence. Placement and memory cases cover proposals, conflicting records, explicit replacement, and unknown answers.

**All projects and model identifiers are invented DEMO data. Images are clearly labelled synthetic renders, not site photographs. The WAV files use a Windows synthetic voice; no real person was recorded.**

Fixture mode uses reviewed structured annotations and makes no model call. Passing it measures software behavior, not field or model accuracy. Real equipment-only photographs and independent review are needed before claiming field performance.

Expected outcomes live separately in `dataset/expected/answers.json`. This directory is not served by the web app or sent to models. Entire projects are assigned to development or evaluation; do not tune using reserved projects and then call them unseen tests.

## Optional model configuration

Fixture checks, document viewing and audio playback need **no API key**. **Ask project**, **Analyze photo with model** and **Extract draft decisions** call the hosted model and may incur charges.

Use **Model settings** to enter a key and a vision/structured-output capable model available to your account. Saving settings makes no model call. The key stays in the local server process memory, is not returned in responses, and is not written to disk by that form.

For persistent local configuration, copy `.env.example` to `.env`, enter your values locally, and restart:

```text
SITE_CONTEXT_PROVIDER=gemini
GEMINI_API_KEY=your-replacement-key-entered-locally
SITE_CONTEXT_MODEL=gemini-3.8-flash
```

Both entry points load `.env` without overriding existing environment variables. The file is ignored by Git and cannot be served by the app. Never share a key in chat or screenshots. Clearing a session key does not erase a value saved in `.env`; restart would load it again.

Photo extraction produces a reviewable observation. The original accepted image is retained under ignored `runtime/uploads` using its SHA-256 identifier. A package label cannot prove contents, and a photo cannot certify internal defects or engineering compliance. Location selections are supplied observations, not automatic camera localization.

The adapter reports model, token usage, and latency. Approximate cost requires the optional USD-per-million-token prices in `.env.example`; unknown prices remain unknown. Confidence is a heuristic, not a calibrated probability. The current 0.85 counting threshold needs independent evaluation.

## MCP

The web interface and MCP server share service logic and the default persistent database, `runtime/site-context.sqlite3`. Starting the web app seeds the generated default records. Scenario-specific meeting updates remain isolated.

Generic local host configuration:

```json
{
  "mcpServers": {
    "site-context": {
      "command": "C:/Users/krish/OneDrive/Desktop/kaya/.venv/Scripts/python.exe",
      "args": ["C:/Users/krish/OneDrive/Desktop/kaya/server.py"]
    }
  }
}
```

For local Streamable HTTP at `http://127.0.0.1:8765/mcp`:

```powershell
.\.venv\Scripts\python.exe server.py --transport streamable-http
```

This configuration is not an Amber integration verified by Kaya. Confirm their transport/authentication with organizers. Do not expose these local unauthenticated endpoints publicly without production authentication and access controls.

Tools: `capabilities`, `import_project`, `reconcile_delivery`, `check_placement`, `ingest_meeting`, `find_decisions`, `inspect_photo`, `extract_meeting_decisions`.

Schemas are in `site_context/models.py`; smaller examples remain in `samples/`. References are supplied evidence pointers. Exact-quote validation does not independently authenticate documents or prove that a quote entails an extracted claim. Meeting statements never silently override approved records, and the service does not approve receipt or installation.

## Tests

The environment is already installed locally. For another computer use Python 3.10+ and install `requirements.txt` in a virtual environment. The official MCP SDK v1 maintenance line is pinned for this Python environment.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tools/evaluate_dataset.py
.\.venv\Scripts\python.exe demo.py
```

`Start Demo.cmd` still runs the original small MCP client/server test. It deliberately disables model calls even when a key is configured. Reports are saved under ignored `runtime/`.

Tests validate all scenarios, linked records/media, WAV timestamp bounds, duplicate/partial receipts, uncertainty, units, quotes, persistence, supersession, conflicts, unseen inputs, mock model HTTP, local API requests, secret/answer-file restrictions, cross-origin protection and media byte ranges.

## Regeneration

Generation calls no AI API. Optional `requirements-dev.txt` provides Pillow and ReportLab. Rendering uses Windows Segoe UI; audio uses an installed Windows SAPI voice. Voice and durations may vary across machines.

```powershell
python tools/build_dataset.py
powershell -File tools/generate_audio.ps1
python tools/finalize_audio.py
```

The finalizer must run after rebuilding records to restore measured audio timings. Keep custom user records separate from the generated corpus.

## Verification limits and remaining work

- Browser interaction QA was blocked because Computer Use could not establish the browser URL confidently. Local API checks and JavaScript syntax checks passed; visual/browser behavior still needs manual review.
- No live AI call was made during this build. Actual extraction accuracy, latency and cost remain to be measured with your account.
- Raw PO/PDF upload extraction and drawing interpretation are not implemented. Import project JSON; supplied PDFs are human-readable examples.
- Synthetic audio playback and timestamp citations are implemented. Automatic audio transcription and live call capture remain unimplemented; decision extraction uses supplied transcript segments.

## References

- [Kaya requirements](https://kaya-ai-grand-challenge.devpost.com/)
- [Round 1 data and tools](https://kaya-ai-grand-challenge.devpost.com/resources)
- [MCP Python SDK v1](https://py.sdk.modelcontextprotocol.io/v1/)
- [OpenAI vision inputs](https://developers.openai.com/api/docs/guides/images-vision)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

## Connection recovery

If the page reports that it cannot reach the backend, keep Start Web.cmd running, refresh the page, or use Retry connection. No API key is needed to load fixture data. The interface is served by the Python application, not a static file preview.


## Ask project with Gemini

Open **Ask project**, choose a project database and enter a question. Optionally attach an equipment-only JPEG, PNG or WebP up to 6 MB. Add a confirmed room/zone and asset ID for placement, or select a shipment for delivery reconciliation. Click **Ask project**. Answers include expandable citations with exact quotes and the retrieved database record. Missing context and conflicting records stay visible. Questions are independent; include the asset or order ID again in follow-ups.

The ignored `.env` in the project folder is ready for your replacement `GEMINI_API_KEY`. Restart `Start Web.cmd` after editing it. The default is `gemini-3.8-flash`. Existing OpenAI integration remains available via `SITE_CONTEXT_PROVIDER=openai`, `OPENAI_API_KEY`, and an appropriate model ID. Settings never expose key values. The existing OpenAI Python library is used as a client for Google's documented compatibility endpoint; Gemini requests go to Google, not OpenAI. No new framework is needed.

This is retrieval-augmented generation (RAG) using scoped SQLite records. Small projects send all imported records for that project; large projects use bounded lexical retrieval and report incomplete coverage. No vector database, embeddings, LangChain or LangGraph is required at this scale. The model cannot run SQL or alter records. Supported sources are structured project snapshots and synthetic timestamped meeting records, not arbitrary files on your computer. Raw PDF ingestion, speech transcription, autonomous workflows, and the Kaya production connector remain unimplemented.

The backend validates every generated evidence ID and exact quote, and runs existing deterministic placement/delivery checks when sufficient context is provided. Citation validation proves the quote exists, not that the model interpreted it correctly. A person must review the answer and extracted photo labels. Image extraction and question answering use up to two provider calls. No live model accuracy or field performance is claimed by the offline tests.

Gemini references: [OpenAI compatibility](https://aistudio.google.com/docs/openai), [Gemini 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash).

## Database requirements and visible conditions

Expected equipment conditions are immutable `Requirement` records in SQLite, scoped to a project, with a subject, statement, optional asset ID, and source. Add them using the `import_requirement` MCP tool or POST `/api/requirement` with `{"requirement": {...}}`. A changed requirement uses a new ID. The example `samples/requirements/water-purifier-full.json` is a user-defined test requirement, not a manufacturer specification. Importing that file is separate from starting the app; it is not automatically seeded into every project.

Ask project retrieves these database rows and shows them under **Saved project requirements**. Photo extraction receives the applicable project's requirements as data and returns visible condition observations with requirement IDs. The same code supports different subjects and statements; no equipment-specific expected states are built into the prompts or comparison logic. The answer cites the stored requirement and photo evidence. An opaque enclosure, missing reference mark, uncertain identity or low-confidence condition must stay unconfirmed. A visible match is a draft observation, not proof that the equipment is safe or generally proper.
