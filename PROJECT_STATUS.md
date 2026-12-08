# APM Integrations OAuth Agent

## Status as of 2026-12-08 Assigment

All eight Prebuilt guides were migrated in the existing repository. Dropbox was applied first and passed the cache and provenance checks before the rest of the rollout. The original guide generation dates, claim wording, and claim statuses were preserved.

| Provider | Publication status | Evidence excerpts | Obsolete quotations removed from claims without supported status |
| --- | --- | ---: | ---: |
| Dropbox | Migrated | 12 | 1 |
| Slack | Migrated | 11 | 3 |
| GitHub | Migrated | 15 | 1 |
| Google Drive | Migrated | 18 | 2 |
| Notion | Migrated | 12 | 1 |
| Asana | Migrated | 11 | 0 |
| Linear | Migrated | 13 | 1 |
| Discord | Migrated | 12 | 7 |
| **Total** | **8 guides** | **104** | **16** |

## Implementation decisions

- The migration uses the Phase 5B scraper and reauthorizes the requested and final URLs before storing evidence. It verifies each supported claim and assessment quotation against the same cited page with the existing case-sensitive quotation matcher. It stores contiguous excerpts from the fresh page and drops unused historical excerpts that lack a match. A missing required quotation blocks that guide.
- Google Drive and Linear served Markdown under the scraper’s default content negotiation. Migration requests HTML so the historical quotations can match as rendered. The ordinary ingestion request keeps its existing content negotiation.
- The migration commits verified citation rows to SQLite before replacing the guide JSON. It keeps a byte-for-byte backup alongside each original guide as `data/guides/<provider>.*.json.bak`. Guide-local citation IDs remain stable and the source records carry the new SQLite chunk IDs. If replacement fails, a retry can reuse previously committed verified excerpts.
- Schema version 3 keeps prior shared rows addressable and restricts retrieval, index counts, and ingestion caching to current rows. Identical reingestion retains active IDs. Migration excerpts have no embeddings and stay outside the vector index. Old revisions accrue when documents change. Any future retention feature will need to account for published citation IDs.
- FastAPI public guide endpoints and MCP cached guide tools apply the existing publication validator. React uses the public guide endpoint when its catalog lists a cached provider. Explicit refresh and custom research still use the existing research endpoint.
- Fixed two Phase 5B regressions found during verification. The final workflow node now reads the session ID before reauthentication, and the private evidence serializer reads the approval timestamp from its row.
- The source snapshots in guide JSON allow cache reads without SQLite lookups. The local SQLite file contains the reconstructed provenance and remains Git-ignored. Keep it with the workspace when transferring database-backed evidence.

## Windows commands

Run backend commands from `backend`.

```powershell
.\venv\Scripts\python.exe -m app.guides.migration dropbox --dry-run
.\venv\Scripts\python.exe -m app.guides.migration all --apply
$testBase = Join-Path $PWD ('venv\pytest-' + [guid]::NewGuid())
$env:NVIDIA_API_KEY = ''
$env:HF_HUB_OFFLINE = '1'
.\venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp $testBase tests test_discovery_phase5b.py
```

Use dry-run to diagnose a restored historical guide. It reports missing citations without writing the guide or the database. The batch CLI exits nonzero if a provider is blocked or fails validation. Successful providers remain saved.

Run `npm.cmd run build` and `npm.cmd run lint` from `frontend`.

## Verification and pending work

- Backend regression and Phase 5B security suite passed all 339 tests. The suite covers scraper, source authorization, ingestion, vector-store isolation, research workflow, migration quotation matching, and stable shared IDs across reingestion.
- All eight original backups matched the pre-migration Git files after normalizing line endings. All 68 supported claims retained their wording and status. All 104 published source records resolved to matching official SQLite rows.
- All eight guides returned cache hits through the guide service, public API, and MCP cached tool with the research executor, scraper, embedding loader, Nemotron call, and DNS blocked. The integration research POST returned a Dropbox cache hit under the same guards. In this test, median raw JSON load was 20.5 ms and median in-process HTTP retrieval was 220.3 ms.
- A final all-provider dry run reported all eight guides as already publication-safe.
- Frontend production build and lint completed. Lint reported two existing React warnings in `App.jsx`.
- The Vite frontend and all eight public FastAPI guides passed loopback HTTP smoke checks with live research disabled.
- MCP stdio tool discovery and Dropbox cache retrieval passed. Before the remaining migrations, the MCP cached tool rejected an unmigrated guide.
- Interactive browser verification remains pending. Browser automation stopped when it could not verify the current Chrome URL. No OAuth installation or provider approval was performed.
- Paid API calls and the live Nemotron test were excluded from verification.

## Phase 5B Files 1–13 verification

- Compilation and import checks passed for the Phase 5B modules and the MCP server. The final complete backend pytest run passed **348 tests** in **49.86 seconds**, including eight MCP and interoperability cases.
- The offline suite checks session isolation, exact source authorization, approval generation, redirect provenance, and publication safety. The FastAPI and MCP tests also verified that tokens and source decisions work across transports, revocation during DNS prevents the approval write, and revocation during research prevents report delivery.
- MCP retains its seven existing tool names and legacy response formats. It adds session creation, inspection and revocation, and session-scoped confirmation, listing, rejection and revocation of sources. Existing discovery and verified research accept an optional session token. Private research and confirmation require explicit consent and the existing `ENABLE_SESSION_SOURCE_RESEARCH` flag. Cached guides work with `ENABLE_LIVE_RESEARCH=false`.
- The initial 339-test baseline ran before the database override was added. The discovery tests created and revoked synthetic approvals in the configured workspace database. The database was never reset. Backend pytest now points the app at temporary SQLite storage before collection.
- The stdio client negotiated with the actual MCP process and exercised tool discovery, Dropbox lookup and the session lifecycle. Verified research and DNS behavior used controlled test doubles. Live inference, an authenticated provider OAuth setup, and deployment verification remain pending. Additional spend was ₹0.

Run the full offline suite and start the MCP server from `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m app.mcp_server
```

For a custom provider, start with `discover_provider`. If the report needs user-confirmed evidence, create a research session and review the exact candidate URLs before calling `confirm_provider_sources`. Pass the session token and explicit acknowledgment to `research_provider`. Use `get_cached_guide` for a library lookup that never invokes inference.

## Six-phase roadmap after Files 14–17

| Phase | Current status |
| --- | --- |
| 1 · Foundation | Local backend, frontend, database and MCP entry points work. External inference connectivity remains unverified in this pass. |
| 2 · Documentation and retrieval | Implemented and covered by the offline backend suite. |
| 3 · Research and verification | Implemented. The unfamiliar-provider integration test exercises the graph, storage and citation checks with controlled network and model outputs. |
| 4 · Frontend | Built and smoke-tested in the browser. Prebuilt guides have direct links and public Markdown/JSON exports. |
| 5A · Prebuilt library | Eight publication-safe guide endpoints verified from a fresh SQLite database with live research disabled. Evaluation dataset and runner are present. |
| 5B · Dynamic sources | All 17 roadmap files implemented. Users can approve exact sources with consent. Private reports stay out of browser history and public export. |
| 6 · Testing, deployment and submission | Local testing, Docker deployment preparation, and root README are complete. Public deployment, Docker image execution and remote submission remain pending. |

- Final backend suite passed **350 tests** in **45.80 seconds** using a fresh workspace test directory. Two added integration tests cover unfamiliar-provider discovery, consent, verified session evidence, cross-session isolation, revocation, publication rejection, and blocked redirects.
- The frontend production build, lint, and all three frontend tests passed. In the browser, the Slack share link opened the guide, and the library displayed all eight prebuilt routes. The controlled Orchard fixture verified that approval requires a selected source and explicit consent, the resulting report stays out of saved history, and ending the session clears the private report.
- The React production bundle was served alongside the API on loopback. No Docker runtime was available for an image smoke test. The Vercel account check was declined. The new changes remain in the local workspace. Additional spend was ₹0.

## Scoped guide library expanded to twelve providers

- Reworked Asana, Discord, Dropbox, GitHub, Google Drive, Linear, Notion, and Slack into scoped, five-step walkthroughs. Added Telegram OpenID Connect, Jira Cloud OAuth 2.0 (3LO), and Spotify Personal Web API guides. The LinkedIn walkthrough remains in the library.
- The updated guides use documented prerequisites, an evidence-backed difficulty rubric, and heuristic engineering ranges. Approval wait and account or administrator dependencies appear separately. Official pages were fetched and cited excerpts were checked against their current content. Credentialed installations and provider approvals were outside this verification.
- Cached guide responses validate and preserve the curated difficulty rating. The browser showed all twelve guides and resolved `Jira Cloud` from the report form with inference disabled. The complete backend suite passed 368 tests. Frontend lint, production build, and all four report utility tests passed.

## Live guides use the walkthrough layout

- Fresh full-guide research now presents verified findings as linked implementation steps and lists open checks together. Existing assessment estimates appear in the same cards. Incomplete difficulty ratings use a provisional rubric range where enough factors are available. Unconfirmed or unsupported details stay out of implementation steps.
- The cached guide view has a **Research current docs** action that bypasses the cache. Local session-source research is enabled for this workspace, and exact source approval and model-processing consent still apply. Deployment defaults remain unchanged.
- The backend suite passed 369 tests, including public and private partial-guide cases. All five frontend tests, lint, and build passed. A browser test used controlled model outputs to verify the partial guide, source review, session cleanup, and a fresh run from a cached guide. External inference was not used.

