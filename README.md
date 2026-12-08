# APM Integrations

Look up an app and see what it takes to register an OAuth client, connect a first user, and launch. A provider OAuth app holds the client identity, redirect settings, and permissions. Users authorize their own accounts. A managed OAuth client can handle registration for supported integrations. [Composio managed OAuth directory](https://docs.composio.dev/toolkits/managed-auth)

**Library** · Asana, Discord, Dropbox, GitHub, Google Drive, Jira, LinkedIn, Linear, Notion, Slack, Spotify, and Telegram. Each guide has a scoped setup example, implementation steps, a difficulty rating, an estimated engineering time, and approval notes. Guides are available without model inference and can be shared by link or exported as Markdown or JSON.

**Research** · Enter an app name or website, or select **Research current docs** from a prebuilt guide. The agent discovers documentation and verifies claims against authorized evidence. Live guides use the same walkthrough layout. Partial results show verified steps and what still needs checking. For unfamiliar providers, review any candidate URLs and explicitly consent before the model processes them. Session-backed reports stay in memory in the browser.

## Run locally

Use Python 3.12 and Node.js 24. On Windows, run the following in two terminals from the repository root.

```powershell
# Terminal 1
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open [the local dashboard](http://localhost:5173). Live generation needs an available NVIDIA inference quota and a server-side `NVIDIA_API_KEY`. For a local demonstration with unfamiliar providers, set `ENABLE_SESSION_SOURCE_RESEARCH=true` and `ENABLE_LIVE_RESEARCH=true` in `backend/.env`. Only use docs you authorize for external model processing. The first live run may download the CPU embedding model. Set `ENABLE_LIVE_RESEARCH=false` for a cached-guide demonstration. Administrative endpoints are disabled by default.

Start the stdio server with `python -m app.mcp_server` from `backend` using the same virtual environment. Use `list_prebuilt_guides` and `get_cached_guide` for the library. For live research, use `discover_provider`, `create_session`, `confirm_provider_sources`, and `research_provider`. `list_provider_sources`, `reject_provider_source`, `revoke_provider_source`, and `revoke_session` manage private access. The full HTTP schema is available at [local API documentation](http://127.0.0.1:8000/docs).

## Design and evidence

```mermaid
flowchart LR
    web[React] --> api[FastAPI]
    stdio[MCP stdio] --> service[Research and guide services]
    api --> service
    service --> library[Validated guide JSON]
    service --> graph[LangGraph discovery and verification]
    graph --> evidence[SQLite with shared and session evidence]
    graph --> model[Nemotron inference and local embeddings]
```

Guide publication requires official citations for app registration, OAuth flow, and permissions. Source decisions bind an exact HTTPS URL to a provider and a session. Fetches validate public DNS and recheck each redirect. SQLite keeps private evidence separate, and revocation or reapproval invalidates older evidence. Published guide snapshots retain verifiable quotations without requiring the development database. Setup effort is a planning estimate. Approval wait comes from provider documentation where available.

| Sample | What the source check established | Account handoff |
| --- | --- | --- |
| GitHub | OAuth app registration is self-service. Organizations can restrict app access to their resources. [Registration](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app) · [Organization controls](https://docs.github.com/en/organizations/managing-oauth-access-to-your-organizations-data/about-oauth-app-access-restrictions) | Registration was verified against docs. Account-side creation remains unverified. |
| Slack | A workspace pilot and Marketplace publication have separate paths. Slack describes up to 10 business days before preliminary feedback and up to 10 weeks for functional review of a new submission. [Distribution](https://docs.slack.dev/app-management/distribution/) · [Marketplace review](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide/) | The app creation page required sign-in. A developer can prepare the manifest before the operator chooses the workspace and submits. |
| Linear | A manifest can prefill the OAuth app. A native agent has an administrator install requirement and a separate distribution path. The checked docs did not specify a review wait. [OAuth manifests](https://linear.app/developers/oauth-app-manifests) · [Native agents](https://linear.app/developers/agents) | The creation URL returned a loading shell. Actual installation remains unverified. |

For a complete example, open [the local LinkedIn guide](http://localhost:5173/?guide=linkedin). It covers member sign-in, optional member posting, an engineering estimate, and five implementation steps. Try `figma.com` on Live research to go outside the prebuilt library. Provider discovery depends on search availability and public documentation.

## Verify and deploy

From `backend`, run `python -m pytest -q -p no:cacheprovider` in the virtual environment. If Windows denies access to its pytest temp directory, pass `--basetemp` with a fresh directory under `backend/venv`. Pytest uses a disposable SQLite database and disables model inference. The dynamic-source tests run FastAPI, LangGraph, authorization, scraping policy, and SQLite with controlled search, HTTP responses, embeddings, and model outputs. From `frontend`, run `npm run lint`, `npm run build`, and `node --test test/reportUtils.test.js`. See [project status](PROJECT_STATUS.md) for verified results and remaining deployment work.

The `Dockerfile` builds a single-origin React and FastAPI service. To run it locally with cached guides and persistent SQLite storage:

```sh
docker build -t apm-integrations .
docker run --rm -p 127.0.0.1:8000:8000 -v apm-data:/var/lib/apm -e ENABLE_LIVE_RESEARCH=false apm-integrations
```

For a hosted version, use a single replica, HTTPS, a writable persistent path for `APM_DATABASE_PATH`, and `/api/health` for health checks. Configure `NVIDIA_API_KEY` only on the backend. For a split deployment, set `VITE_API_URL` when building the frontend and match its public origin in `APM_CORS_ORIGINS` on the backend. Keep administrative endpoints closed and enable session research only for the deployment where you intend to demonstrate it.

[Source repository](https://github.com/Chandhra2004/apm-integrations). The hosted demo and a live external model run are pending. Credentialed provider registration and actual approvals were outside the verification performed.
