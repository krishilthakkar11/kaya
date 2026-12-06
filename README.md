# Site Context - Kaya Track 02 test workbench

Home testing kit: open `http://127.0.0.1:8766/home-lab.html`. Four mock projects, printable labels, and 20 photo cases are included; see `dataset/home-lab/README.md`. Select **Check the equipment's location** for strict identity-and-room checks. Offline checks and missing photos are not reported as vision accuracy.

A local web interface and MCP server for checking deliveries and equipment locations against supplied project records, and retrieving sourced meeting decisions. This prototype is not connected to Kaya production systems.

## Quick start

Clone the repository and open a terminal in the project directory. Use Python 3.12, which was used for local verification. Install FFmpeg and ffprobe on PATH for MP4 checks. An API key is optional for setup, browsing the data, and offline checks.

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python web_app.py --open
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe web_app.py --open
```

Open [the local workbench](http://127.0.0.1:8766) if the browser does not open automatically. Keep the terminal open and press Ctrl+C to stop the server. If that port is occupied, stop the other process or add `--port 8770`.

### Use the workbench

1. **Try the offline checks.** Open **Test Data Library** and run the reserved test cases. You can also inspect sample purchase orders, plans, project records and meeting evidence.
2. **Enable hosted checks with your own key.** Open **Model Settings**, choose **Google Gemini**, **OpenAI**, or **Anthropic Claude**, enter your model ID and API key, and select **Save model settings**. This setting lasts for the running server session. For a persistent local setup, copy `.env.example` to `.env`, add your own key and model, and restart. The repository and submission use an empty key template. Keep your `.env` and local `runtime/` data private.
3. **Run Final Check.** Choose a project and installation or storage. Upload a JPEG, PNG or WebP up to 6 MB, or an MP4 up to 30 seconds and 18 MB. Show the asset tag and the current room sign. Preview the upload and run the check. Read the observed and assigned locations, evidence confidence, cited frames, and next action. Use **Export JSON** for the evidence and timing report.
4. **Ask Project.** Select a project, enter a question, and optionally attach a photo or MP4. Open the answer sources to inspect the record or evidence behind the response.
5. **Print or import.** Print [the equipment sticker sheets](dataset/documents/stickers/all-project-sticker-sheets.zip) at 100% and use the separate door markers. To test your own non-sensitive data, import a project JSON snapshot in **Test Data Library**.

### Connect an MCP client

The same project checks are available through MCP. Configure your client to start `server.py` using your virtual environment's Python and the absolute path to `server.py`. This uses stdio. For local Streamable HTTP, run `.venv/bin/python server.py --transport streamable-http` on macOS/Linux, or `.\.venv\Scripts\python.exe server.py --transport streamable-http` in PowerShell, and connect to `http://127.0.0.1:8765/mcp`.

Start the web workbench once to load its demo projects into the default database, or use `import_project` in MCP to load your own snapshot. To verify supplied room evidence offline call `check_placement`. To read media call `verify_material_placement` with the project, purpose, MIME type and raw base64 payload. The worked MCP setup and delivery lookup are below. The local endpoint is intended for a trusted workstation.

## Code layout

- `server.py` and `web_app.py` are the MCP and browser entry points. Both use the shared logic in `site_context/`.
- `site_context/placement_media.py` handles evidence extraction and the Final Check workflow. `site_context/placement_comparison.py` compares the readings with project assignments.
- `web/app.js` starts the browser workbench. `web/ui/` contains the Final Check, Ask Project, library, model settings, evidence, and report modules.
- `tests/` contains workflow tests. `tools/` contains dataset and verification utilities, and `dataset/` contains the synthetic fixtures.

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

### Configure after launching

Open **Model Settings** in the web app, select a provider, paste your own key, and enter a model available to your account. Select **Save model settings** and open **Final Check** or **Ask Project**. The browser form keeps the key in the running web server’s memory. It does not write to `.env` or configure a separately running MCP server. Saving settings does not call the provider.

| Provider in Model Settings | `SITE_CONTEXT_PROVIDER` | API key variable | Example model ID |
| --- | --- | --- | --- |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` |
| OpenAI | `openai` | `OPENAI_API_KEY` | `gpt-5.4-mini` |
| Anthropic Claude | `anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` |

The examples support vision and structured output. Use a key issued by the selected provider and a model available to that account.

### Configure at startup

Copy `.env.example` to `.env` in the project directory. Use `cp .env.example .env` on macOS/Linux or `Copy-Item .env.example .env` in PowerShell. Edit the file locally and fill in only the selected provider's key. For Claude, for example:

```dotenv
SITE_CONTEXT_PROVIDER=anthropic
SITE_CONTEXT_MODEL=claude-sonnet-5-5
ANTHROPIC_API_KEY=your-own-key
```

Restart the web app or MCP server after editing the file. Both entry points read `.env` at launch, and existing shell environment values take precedence. Git ignores `.env`. Clearing a key in Model Settings clears it for the current web process. If the key is also in `.env`, edit that file before restarting.

Photo extraction produces a reviewable observation. The original accepted image is retained under ignored `runtime/uploads` using its SHA-256 identifier. A package label cannot prove contents, and a photo cannot certify internal defects or engineering compliance. Location selections are supplied observations, not automatic camera localization.

The adapter reports model, token usage, and latency. Approximate cost requires the optional USD-per-million-token prices in `.env.example`; unknown prices remain unknown. Confidence is a heuristic, not a calibrated probability. The current 0.85 counting threshold needs independent evaluation.

## MCP

**FinalCheck** opens on the workbench home screen. Select a project and storage or installation, then upload one JPEG, PNG, WebP (up to 6 MB), or MP4 (up to 18 MB, 30 seconds, 4K). Show the unique asset ID on the item or its box and the fixed room sign. In a video, hold each label steady and keep a continuous view from the sign to the item inside the room. An incidental hand or background person does not affect the placement check. Install FFmpeg and ffprobe on PATH for video. Up to eight timestamped frames go to the configured vision model in one call. The submitted photo or clip remains available in the browser for reviewing this result.

Call the same workflow through MCP with `verify_material_placement` or POST to `/api/verify-material-placement`. The MCP arguments wrap the following fields in `request`; the web endpoint accepts them directly. Set `project_id`, optional `delivery_id`, `purpose` (`storage` or `installation`), `mime_type`, and `media_base64` (raw base64 without a data URL prefix). Import your project allocation snapshot first when starting with an empty MCP database.

### Resolve a supervisor’s delivery reference

The supervisor can ask Amber whether Northstar Facilities’ December 5 delivery was placed correctly. Amber calls `resolve_delivery_reference` with `reference.client_name = "Northstar Facilities"` and `reference.delivery_date = "2026-12-05"`. Client ID, project ID, team ID, shipment ID and delivery ID can also narrow the search. Send only details known from the question or job record. If the result is `needs_clarification`, ask for one of the indicated details.

The sample resolves to project `home-lab-v1`, delivery `DEMO-DLV-1205` and assets `UNIT-A` and `UNIT-B`. Pass the resolved project and delivery IDs to `verify_material_placement`, along with the assignment purpose and one capture for the asset being checked. Report the outcome for that asset. Checking a whole delivery requires evidence for each asset in scope. The web workbench seeds the fictional delivery references on startup. For other deliveries, import records with `import_delivery_reference` after importing the project. Amber or its connected app supplies the media when it calls the tool.

The server compares the observed IDs against the selected project and purpose, and returns a sourced match, mismatch, unresolved evidence or record conflict. Separate views establish placement only when video continuity clearly links the asset and room. Confidence is a heuristic. For example, try project `home-lab-v1` in the web app with the printable labels from the home lab. Upload a view of UNIT-A and ROOM-405 for installation, then try the same evidence against `home-lab-changed-v2`.

The web interface and MCP server share service logic and the default persistent database, `runtime/site-context.sqlite3`. Starting the web app seeds the generated default records. Scenario-specific meeting updates remain isolated.

If FinalCheck returns `next_action=provide_evidence`, show the finding and send a replacement capture with its `follow_up_id` for the same project and purpose. The web form carries this ID automatically. The new capture must clearly connect the tagged asset to the current room. A clear follow-up can resolve the check. An inconclusive follow-up returns `review_with_engineer` and ends the capture request. Repeating the original file skips another model call.

FinalCheck transcribes visible complete labels and partial text before searching the selected project's allocation records. Letter case, Unicode dash variants and word separators are normalized. One spelling edit in an alphabetic word can resolve when a separate identifying code is intact and the lookup is unique. Serial digits and leading zeros remain significant. Partial labels and lookalike characters produce unconfirmed suggestions. A location match requires a readable asset ID and room sign linked in one view or by visible continuity in a video. A clear conflicting sign can trigger an installation hold even when the physical room link remains unverified. Unclear identifiers and missing or conflicting records can require review. The structured report retains the original labels and the matching methods.

With FFmpeg available, an unreadable photo gets one additional model call with rotated views. The report totals usage across both calls.

Example stdio configuration for a local MCP client. Replace both placeholder paths with the absolute paths on your machine. On Windows, the Python executable is inside `.venv/Scripts/`.

```json
{
  "mcpServers": {
    "site-context": {
      "command": "/path/to/kaya/.venv/bin/python",
      "args": ["/path/to/kaya/server.py"]
    }
  }
}
```

For local Streamable HTTP at `http://127.0.0.1:8765/mcp`:

```powershell
.\.venv\Scripts\python.exe server.py --transport streamable-http
```

This configuration is not an Amber integration verified by Kaya. Confirm their transport/authentication with organizers. Do not expose these local unauthenticated endpoints publicly without production authentication and access controls.

Tools include `verify_material_placement`, `resolve_delivery_reference`, `import_delivery_reference`, `capabilities`, `import_project`, `import_requirement`, `reconcile_delivery`, `check_placement`, `ingest_meeting`, `find_decisions`, `inspect_photo`, `extract_meeting_decisions`, and `ask_project`.

Schemas are in `site_context/models.py`; smaller examples remain in `samples/`. References are supplied evidence pointers. Exact-quote validation does not independently authenticate documents or prove that a quote entails an extracted claim. Meeting statements never silently override approved records, and the service does not approve receipt or installation.

## Track 02 submission notes

Site Context checks whether a tagged item is in its assigned installation or storage location. The MCP caller supplies the project, the placement purpose, and a photo or short MP4. Records and footage used for judging should be synthetic equipment and room examples. The bundled PO, asset, room and meeting records are fictional test data.

On macOS, start the web workbench with `.venv/bin/python web_app.py --open`. For MCP stdio, configure the client to launch `.venv/bin/python server.py` using absolute paths. For local Streamable HTTP, run `.venv/bin/python server.py --transport streamable-http` and connect to `http://127.0.0.1:8765/mcp`. Both transports were exercised with a local MCP client. An integration test with Amber itself remains pending. On an empty database import the project record before checking placement. Starting the web workbench seeds the bundled demo records in the default local database.

The Final Check JSON includes `status`, `confidence` on a 0–1 scale, `requires_human_review`, `next_action`, and `findings[].sources` with document IDs and locators. Video citations identify sampled timestamps. Project citations point to the exact allocation in the record. The confidence shown in the UI describes evidence strength. A checked room sign can conflict with the assignment even when the video's physical room link is unverified, in which case the placement confidence is 0 and the result asks the operator to verify on site. Ask Project gives a separate heuristic score based on the model's cited answer and caps it with any deterministic checks. Unverified claims and inconclusive placement go to human review. `provide_evidence` requests a clearer capture and `review_with_engineer` directs the operator to the project engineer. Receipt, installation and safety approvals are human decisions.

The app accepts user-supplied evidence and provides no live recording or people-tracking workflow. Keep real people out of submitted demo footage. The model is instructed to ignore incidental people and never identify or locate them. Hosted checks send supplied photos or sampled frames to the configured provider. The web workbench keeps accepted Ask Project media under local `runtime/uploads`. Meeting examples use synthetic speech or text and cite timestamped segments.

### Model, cost and timing

Bring your own API key for hosted checks. For the submitted demo, we recommend `gemini-3.5-flash-lite` as the starting model because it completed the local benchmark. `gemini-3.8-flash` is an optional higher-capability comparison for difficult footage. Select your model in Model Settings or set `SITE_CONTEXT_MODEL` in `.env`. The template and application currently default to Gemini 3.8 Flash. The project also supports OpenAI and Anthropic Claude. Gemini Flash-Lite is the model used for the measured run below. Google documents routing the legacy Gemini 2.5 Flash alias to 3.5 Flash-Lite. [Google model deprecations](https://aistudio.google.com/docs/deprecations#gemini-2.5-flash-models)

| Run | Model cost | Measured server time |
| --- | --- | --- |
| Fresh Final Check on a synthetic 4-second MP4, 8 sampled frames, Gemini 3.5 Flash-Lite | **$0.00546 estimated** | **4.91 s** end to end on the server, **4.81 s** model time |
| Same clip, Gemini 3.8 Flash | No estimate available | HTTP 503 after **6.12 s**, with no completed verdict |
| MCP Final Check reusing saved readings | $0 additional model cost | 6–7 ms in the local audit |
| Offline MCP placement using supplied room evidence | $0 | 0.3–0.6 ms in the local audit |

The fresh run requested and reported `gemini-3.5-flash-lite`. It processed 9,424 input tokens and 1,052 output tokens in one model call. The estimate uses standard paid rates of $0.30 and $2.50 per million input and output tokens. These are single-run observations from December 6, 2026. Transfer time, browser rendering, billing-plan adjustments and tax are excluded. Pricing and availability can change. [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) · [Gemini 3.8 Flash pricing](https://aistudio.google.com/docs/models/gemini-3.8-flash#pricing)

To measure another run, use a fresh synthetic clip and export its Final Check JSON. Read `elapsed_seconds` for total server time, `metrics.latency_seconds` for provider time, `metrics.model` and `metrics.reported_model` for model identification, and the input/output token counts. Multiply each token count by its rate per million and divide by one million, then add the two figures. Set the optional rate fields from `.env.example` for estimates inside the export. A report that says it reused saved readings measures replay rather than a fresh provider call.

Round 1 asks for the track and chosen challenge, division, repository with setup README, a demo video up to five minutes, an eight-to-ten-slide pitch deck, and every team member's name and affiliation. Show a realistic placement match, a mismatch, and an unreadable or conflicting case with its human handoff. Include the MCP call and structured result, evidence links, confidence, and the fresh-run cost and timing from the benchmark above. [Kaya Devpost requirements](https://kaya-ai-grand-challenge.devpost.com/#requirements)

## Tests

After completing Quick start, run the tests with your virtual environment’s Python. The project pins the official MCP Python SDK v1.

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

- The web workbench has been exercised in Chrome with synthetic fixtures and saved model readings. The local MCP smoke test verifies the tool protocol and decision behavior.
- The hosted timing and cost are measurements from one synthetic clip and do not establish field accuracy, production latency, or a service-level objective.
- Raw PO/PDF upload extraction and drawing interpretation are not implemented. Import project JSON; supplied PDFs are human-readable examples.
- Synthetic audio playback and timestamp citations are implemented. Automatic audio transcription and live call capture remain unimplemented; decision extraction uses supplied transcript segments.

## References

- [Kaya requirements](https://kaya-ai-grand-challenge.devpost.com/)
- [Round 1 data and tools](https://kaya-ai-grand-challenge.devpost.com/resources)
- [MCP Python SDK v1](https://py.sdk.modelcontextprotocol.io/v1/)
- [OpenAI vision inputs](https://developers.openai.com/api/docs/guides/images-vision)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Claude structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)

## Connection recovery

If the page reports that it cannot reach the backend, confirm that the web server started in Quick start is still running, then refresh the page or use Retry connection. No API key is needed to load fixture data. The interface is served by the Python application, not a static file preview.


## Ask Project with a configured model

Open **Ask project**, choose a project database and enter a question. Optionally attach a JPEG, PNG or WebP up to 6 MB, or an MP4 up to 30 seconds, 18 MB, and 4K. Video needs FFmpeg and ffprobe on PATH. The model receives up to eight sampled frames, and the accepted clip is saved locally for playback from the answer. Add a confirmed room/zone and asset ID for placement, or select a shipment for delivery reconciliation. Click **Ask project**. Answers include expandable citations with exact quotes and the retrieved database record. Missing context and conflicting records stay visible. Questions are independent; include the asset or order ID again in follow-ups.

Ask Project uses the provider configured in [Model settings](#optional-model-configuration). Gemini requests use Google’s compatibility endpoint, OpenAI requests use the Responses API, and Claude requests use Anthropic’s Messages API.

This is retrieval-augmented generation (RAG) using scoped SQLite records. Small projects send all imported records for that project; large projects use bounded lexical retrieval and report incomplete coverage. No vector database, embeddings, LangChain or LangGraph is required at this scale. The model cannot run SQL or alter records. Supported sources are structured project snapshots and synthetic timestamped meeting records, not arbitrary files on your computer. Raw PDF ingestion, speech transcription, autonomous workflows, and the Kaya production connector remain unimplemented.

The backend validates every generated evidence ID and exact quote, and runs existing deterministic placement/delivery checks when sufficient context is provided. Citation validation proves the quote exists, not that the model interpreted it correctly. A person must review the answer and extracted photo labels. Image extraction and question answering use up to two provider calls. No live model accuracy or field performance is claimed by the offline tests.

Gemini references: [OpenAI compatibility](https://aistudio.google.com/docs/openai), [Gemini 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash).

## Database requirements and visible conditions

Expected equipment conditions are immutable `Requirement` records in SQLite, scoped to a project, with a subject, statement, optional asset ID, and source. Add them using the `import_requirement` MCP tool or POST `/api/requirement` with `{"requirement": {...}}`. A changed requirement uses a new ID. The example `samples/requirements/water-purifier-full.json` is a user-defined test requirement, not a manufacturer specification. Importing that file is separate from starting the app; it is not automatically seeded into every project.

Ask project retrieves these database rows and shows them under **Saved project requirements**. Photo extraction receives the applicable project's requirements as data and returns visible condition observations with requirement IDs. The same code supports different subjects and statements; no equipment-specific expected states are built into the prompts or comparison logic. The answer cites the stored requirement and photo evidence. An opaque enclosure, missing reference mark, uncertain identity or low-confidence condition must stay unconfirmed. A visible match is a draft observation, not proof that the equipment is safe or generally proper.
