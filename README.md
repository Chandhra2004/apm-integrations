# APM Integrations

APM Integrations helps AI agent builders plan and implement OAuth connections. Look up a provider to see how to register an app, which permissions to request, what approval applies, and where a developer, administrator, or end user needs to act.

A provider OAuth app identifies the developer's integration and defines its callbacks and permissions. Each end user authorizes their own account. Some providers are supported by managed OAuth, so checking whether you need to register your own client is an early decision. [Composio managed OAuth directory](https://docs.composio.dev/toolkits/managed-auth)

## Evaluator walkthrough

| Try | What to look for |
| --- | --- |
| Open [LinkedIn](http://localhost:5173/?guide=linkedin) | A cached, self-service setup guide with a 2.5–6 hour engineering estimate, steps, citations, and Markdown export. |
| Compare [Slack](http://localhost:5173/?guide=slack) and [Google Drive](http://localhost:5173/?guide=google-drive) | Slack's workspace pilot differs from Marketplace review. Google's review depends on audience and scope classification. Engineering time and approval wait appear separately. |
| Enter **figma.com** in **Live research** | Figma is outside the library. The app runs discovery, retrieval, claim verification, and guide assembly for this request. Look for the live label, cited steps, and any unresolved checks. |
| Expand the assessment and open **Sources** or **Trace** | Inspect the basis for the estimate, source excerpts, unknowns, and the workflow stages that ran. |

The take-home has 12 prebuilt guides. Adding providers to the library requires evidence review. Research requests can cover providers beyond the library.

## Live example · Figma

On December 9, 2026, I submitted **Figma** through the same FastAPI endpoint the browser uses, with a fresh SQLite database and actual Nemotron inference. The library lookup returned `404`. The research request returned `200` in **95.9 seconds**, with `origin=live`, `cache_hit=false`, and a **partial** guide. The run classified five of eight claims as supported. That count describes this run's verification results.

| Returned step | What the guide established |
| --- | --- |
| Register the OAuth app | Associate the app with a Figma team or organization. |
| Connect an account | Exchange the authorization code using HTTP Basic client authentication and the documented form fields. |
| Confirm the approval path | Public OAuth apps go through Figma review. Prepare instructions and reviewer access as applicable. |

The report left callback requirements, the minimum scope, token handling, and approval duration as open checks. It withheld the setup estimate and difficulty rating at that level of coverage. I checked the returned steps against Figma’s documentation. Account-side registration, installation, and review were outside the run. [Figma OAuth apps](https://developers.figma.com/docs/rest-api/oauth-apps/) · [Figma REST API scopes](https://developers.figma.com/docs/rest-api/scopes/)

The first run found the REST API overview and put general API facts under callback and security headings. The dedicated OAuth page also contained two stray NUL characters that prevented indexing. I added the official OAuth and scope pages as discovery fallbacks, fixed the HTML extraction case, and added a check for off-topic setup steps. The final run indexed the OAuth and scope pages even though web search failed. One verification batch failed after retries, so the run retained the findings it could verify. Live timing and coverage vary with search, source availability, and model output.

Enter **figma.com** in the UI, or use this PowerShell example to repeat the API request with targeted recovery disabled. I verified that the report from the live run exports as Markdown with the cited steps and open checks.

```powershell
$request = @{ provider = 'figma'; prefer_cache = $false; max_recovery_attempts = 0 }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/integrations/research `
  -Method Post -ContentType 'application/json' -Body ($request | ConvertTo-Json)
```

## Run locally

Use Python 3.12 and Node.js 24. Run these commands from the repository root in separate PowerShell terminals.

```powershell
# Backend
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Frontend
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open the [dashboard](http://localhost:5173) or [API documentation](http://127.0.0.1:8000/docs). The prebuilt library works without inference. For live guides, put your NVIDIA key in `backend/.env` and set `ENABLE_LIVE_RESEARCH=true`. The first run may download the local embedding model. To test session-scoped source review locally, set `ENABLE_SESSION_SOURCE_RESEARCH=true`, restart the backend, and explicitly consent before using the chosen pages for inference. Keep credentials and SQLite files local.

## Technology stack

| Layer | Technology and role |
| --- | --- |
| Web interface | **React, Vite, CSS, Lucide** render the guide library, source review, reports, and exports. |
| API and schemas | **FastAPI, Uvicorn, Pydantic** expose the HTTP endpoints and validate requests and structured model output. |
| Orchestration | **LangGraph** routes a typed research state through discovery, retrieval, verification, recovery, and reporting. |
| Model | **NVIDIA Nemotron 3.5 Lightning** through the OpenAI-compatible client drafts and verifies claims. |
| Discovery and ingestion | **DDGS** finds candidate documentation. A restricted HTTPS scraper with **Beautiful Soup** extracts authorized pages before chunking and indexing. |
| Retrieval and storage | **Sentence Transformers** `all-MiniLM-L6-v2` produces local embeddings. **NumPy** ranks by cosine similarity. **SQLite and SQLAlchemy** store provider data, evidence, and session decisions. |
| Agent interface | **MCP Python SDK / FastMCP** exposes the research and library tools over stdio. |
| Delivery and tests | **Docker** packages one origin for the UI and API. **pytest, FastAPI TestClient, and Node's test runner** exercise the flows. |

## Architecture

```mermaid
flowchart LR
    web["React dashboard"] --> api["FastAPI HTTP API"]
    host["MCP host"] --> mcp["FastMCP stdio server"]
    api --> service["Guide and research services"]
    mcp --> service
    service --> lookup{"Published guide available?"}
    lookup -->|Cache hit| library["Validated JSON guides"]
    lookup -->|Cache miss or refresh| workflow["LangGraph research workflow"]
    workflow --> discovery["DDGS and curated source discovery"]
    workflow --> policy["Source authorization and session registry"]
    policy --> scraper["HTTPS fetch, redirect checks, redaction"]
    scraper --> embed["Text chunks and local embeddings"]
    embed --> sqlite[("SQLite evidence and approvals")]
    policy --> sqlite
    sqlite --> retrieve["Vector ranking and evidence retrieval"]
    retrieve --> workflow
    workflow --> model["Nemotron draft and verification"]
    workflow --> assemble["Cited report and assessment"]
    library --> result["Guide response"]
    assemble --> result
    result --> api
    result --> mcp
```

### LangGraph research flow

```mermaid
flowchart TD
    start["Initialize and authorize"] --> discover["Discover documentation"]
    discover -->|Source review needed| confirm["Return source confirmation request"]
    confirm -.->|User approves exact URLs and retries| start
    discover -->|Eligible sources| ingest["Fetch, chunk, and index"]
    discover -->|Reusable indexed evidence| retrieve["Retrieve evidence by topic"]
    ingest --> retrieve
    retrieve --> draft["Draft structured claims"]
    draft --> verify["Verify support and check exact quotations"]
    verify -->|Missing coverage and retry budget| recovery["Targeted evidence recovery"]
    recovery --> verify
    verify --> finalcheck["Revalidate evidence access"]
    finalcheck --> report["Assemble completed, partial, or insufficient-evidence response"]
    discover -->|No usable evidence| report
```

The graph carries provider identity, source decisions, evidence chunks, claims, and coverage. A model can draft and judge claims, and deterministic checks confirm that each accepted quotation appears in the cited evidence. The report keeps verified steps and open checks separate. A user or administrator creates the provider app, configures credentials, grants consent, and submits any required review.

The web app uses `GET /api/guides/{provider}` for cached guides and `POST /api/integrations/research` for fresh research. If a source needs approval, it uses `POST /api/sessions` and `POST /api/sources/confirm` before retrying with the session token.

## MCP tools

Run `python -m app.mcp_server` from `backend` with the virtual environment active. Configure an MCP host to run that command over stdio. For MCP Inspector on Windows, use `npx -y @modelcontextprotocol/inspector .\venv\Scripts\python.exe -m app.mcp_server`.

| Task | Tools |
| --- | --- |
| Find providers and published guides | `search_integrations`, `list_prebuilt_guides`, `get_cached_guide` |
| Read a guide or run research | `get_oauth_guide`, `research_provider` |
| Find and retrieve evidence | `discover_provider`, `search_documentation` |
| Manage a private session | `create_session`, `get_session`, `revoke_session` |
| Manage exact source permissions | `confirm_provider_sources`, `list_provider_sources`, `reject_provider_source`, `revoke_provider_source` |

**Example.** Call `get_cached_guide` with `provider_name="Slack"` for the published snapshot or `research_provider` with `provider_name="Figma"` to run research. If the requested source needs confirmation, create a session and approve the exact URL after review and consent. Session-confirmed evidence stays private and is ineligible for the published library.

## Decisions and trade-offs

- **Fast answer and fresh answer.** The prebuilt path serves citation-validated JSON without inference. The live path gathers current evidence and can return a partial guide while launch questions are still open.
- **Evidence and estimates.** Provider requirements link to source excerpts. Difficulty and engineering hours come from a planning rubric. Provider review time appears separately when supported.
- **Public and session-scoped evidence.** Curated official sources can enter the shared index. Exact user-approved URLs stay scoped to their session. The scraper validates public DNS and every redirect. Revalidation blocks revoked evidence. Public guides can be exported, and private session reports stay in the browser tab.
- **A focused take-home.** The app researches and explains setup. Credentialed registration, OAuth installation, and provider submissions require a human and were outside this verification.



## Verify and deploy

```powershell
# From backend
$testBase = Join-Path $PWD ('venv\pytest-' + [guid]::NewGuid())
.\venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp $testBase

# From frontend
npm.cmd run lint
npm.cmd run build
node --test test/reportUtils.test.js
```

The backend suite passed **373 tests** after the Figma fixes. It uses disposable SQLite storage and controlled external responses. The evaluation dataset and runner under `backend/app/evaluation` check selected reference answers and citation behavior. Those checks measure performance on the selected cases. A live evaluation run can consume model quota.

The Dockerfile builds a single-origin service with a persistent SQLite volume. For hosting, configure HTTPS, a persistent database path, a server-side inference key, and `/api/health`. For separate frontend and API hosts, configure `VITE_API_URL` and `APM_CORS_ORIGINS`. A public hosted URL is pending.

[GitHub source branch](https://github.com/Chandhra2004/apm-integrations/tree/main)
