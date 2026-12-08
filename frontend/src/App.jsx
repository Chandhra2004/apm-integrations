
import { useEffect, useState, useRef } from "react";
import Assessment from "./Assessment.jsx";

import {
  Workflow,
  LayoutDashboard,
  Library,
  Search,
  History,
  Network,
  Activity,
  ArrowRight,
  ExternalLink,
  ShieldCheck,
  Download,
  Menu,
  X,
  LoaderCircle,
  AlertCircle,
  BookOpen,
  Database,
  Bot,
} from "lucide-react";

import "./App.css";

// ==========================================
// CONFIGURATION
// ==========================================

const API = (
  import.meta.env.VITE_API_URL ||
  "http://localhost:8000"
).replace(/\/$/, "");

const GUIDE =
  "Generate a complete OAuth integration guide for an AI agent builder, including setup requirements, permissions, approval, effort and limitations.";

const NAV = [
  ["Overview", LayoutDashboard],
  ["Integrations", Library],
  ["Live research", Search],
  ["History", History],
  ["MCP tools", Network],
  ["System status", Activity],
];


const GROUPS = [
  [
    "Setup",
    [
      "app_registration",
      "oauth_flow",
      "redirect_uri",
      "setup_effort",
    ],
  ],
  ["Permissions", ["permissions"]],
  ["Approval", ["approval", "approval_timeline"]],
  ["Security", ["security"]],
  [
    "Agent access",
    [
      "agent_capabilities",
      "human_intervention",
      "limitations",
    ],
  ],
];

// ==========================================
// UTILITY FUNCTIONS
// ==========================================

const label = (value) =>
  String(value || "Unknown")
    .replaceAll("_", " ")
    .replace(/^./, (character) =>
      character.toUpperCase()
    );

function safeUrl(value) {
  try {
    const url = new URL(value);

    return url.protocol === "https:" &&
      !url.username &&
      !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

async function request(path, options = {}) {
  const response = await fetch(
    API + path,
    options
  );

  if (!response.ok) {
    throw new Error(
      `Backend request failed (${response.status}).`
    );
  }

  return response.json();
}

function readHistory() {
  try {
    const history = JSON.parse(
      localStorage.getItem("apm-reports-v1") || "[]"
    );

    return Array.isArray(history)
      ? history.filter(
          (report) =>
            report &&
            Array.isArray(report.claims) &&
            typeof report.provider === "string"
        )
      : [];
  } catch {
    return [];
  }
}

// ==========================================
// REUSABLE COMPONENTS
// ==========================================

function Link({ url, children }) {
  const href = safeUrl(url);

  return href ? (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
    >
      {children}
      <ExternalLink size={13} />
    </a>
  ) : (
    <span>{children}</span>
  );
}

function Badge({ status }) {
  return (
    <span
      className={
        "badge " + String(status).toLowerCase()
      }
    >
      {label(status)}
    </span>
  );
}

// ==========================================
// STRUCTURED RESEARCH REPORT
// ==========================================

function Report({ report: r }) {
  const [tab, setTab] = useState("All");

  const sources = r.sources || [];
  const claims = r.claims || [];
  const v = r.verification_summary || {};

  const visible =
    tab === "All"
      ? claims
      : claims.filter((claim) =>
          GROUPS.find(
            (group) => group[0] === tab
          )?.[1].includes(claim.category)
        );

  function exportReport() {
    const url = URL.createObjectURL(
      new Blob(
        [JSON.stringify(r, null, 2)],
        {
          type: "application/json",
        }
      )
    );

    const anchor = document.createElement("a");

    anchor.href = url;

    anchor.download = `${r.provider.replace(
      /[^a-z0-9-]/gi,
      "-"
    )}-oauth-report.json`;

    anchor.click();

    setTimeout(
      () => URL.revokeObjectURL(url),
      1000
    );
  }

  return (
    <section className="report">
      <div className="section-head">
        <div>
          <div className="eyebrow">
            RESEARCH REPORT
          </div>

          <h2>{label(r.provider)}</h2>

          <p>{r.question}</p>
        </div>

        <button
          className="secondary"
          onClick={exportReport}
        >
          <Download size={16} />
          Export JSON
        </button>
      </div>

      <div className="inline">
        <Badge status={r.status} />

        <span className="muted">
          {r.generated_at
            ? new Date(
                r.generated_at
              ).toLocaleString()
            : ""}
        </span>
      </div>
        {/* {r.assessment && (
          <Assessment assessment={r.assessment} />
        )} */}
      {/* REPORT METRICS */}

      <div className="metrics">
        <div className="panel">
          <small>Difficulty · heuristic</small>
          <h3>{r.difficulty || "Unknown"}</h3>
        </div>

        <div className="panel">
          <small>Claim support rate</small>

          <h3>
            {v.total_claims &&
            v.support_rate != null
              ? `${v.support_rate}%`
              : "N/A"}
          </h3>

          <small>Not measured accuracy</small>
        </div>

        <div className="panel">
          <small>Supported claims</small>

          <h3>
            {v.supported ?? 0}/
            {v.total_claims ?? claims.length}
          </h3>
        </div>

        <div className="panel">
          <small>Evidence chunks</small>
          <h3>{sources.length}</h3>
        </div>
      </div>

      {/* ESTIMATES */}

      <div className="two">
        <div className="panel">
          <h3>Setup estimate</h3>
          <p>{r.setup_estimate || "Unknown"}</p>
        </div>

        <div className="panel">
          <h3>Approval estimate</h3>
          <p>{r.approval_estimate || "Unknown"}</p>
        </div>
      </div>

      <p className="notice">
        <ShieldCheck size={18} />

        {r.testing_status ||
          "Documentation research only."}

        {" Unsupported claims are not implementation instructions."}
      </p>

      {/* UNANSWERED QUESTIONS */}

      {!!r.unanswered_questions?.length && (
        <div className="panel">
          <h3>Open questions</h3>

          <ul>
            {r.unanswered_questions.map(
              (question, index) => (
                <li key={index}>{question}</li>
              )
            )}
          </ul>
        </div>
      )}

      {/* RESEARCH ERRORS */}

      {!!r.errors?.length && (
        <div className="notice">
          Some research steps failed. Results may
          be incomplete. Consult local backend logs.
        </div>
      )}

      {/* UNCONFIRMED SOURCES */}

      {!!r.unconfirmed_candidates?.length && (
        <div className="panel">
          <h3>Unconfirmed sources</h3>

          <p>
            These candidates have not been accepted
            as official evidence.
          </p>

          {r.unconfirmed_candidates.map(
            (source, index) => (
              <p key={index}>
                <Link url={source.url || source.href}>
                  {source.title ||
                    source.url ||
                    source.href ||
                    "Candidate"}
                </Link>
              </p>
            )
          )}
        </div>
      )}

      {/* REPORT NAVIGATION */}

      <div
        className="tabs"
        aria-label="Report sections"
      >
        {[
          "All",
          ...GROUPS.map((group) => group[0]),
          "Sources",
          "Trace",
        ].map((item) => (
          <button
            key={item}
            className={
              tab === item ? "active" : ""
            }
            onClick={() => setTab(item)}
          >
            {item}
          </button>
        ))}
      </div>

      {/* SOURCE EXPLORER */}

      {tab === "Sources" ? (
        <div className="stack">
          {sources.map((source, index) => (
            <details
              className="panel"
              key={source.source_id || index}
            >
              <summary>
                {source.source_id} · {source.title}
              </summary>

              <p>
                <Link url={source.source_url}>
                  Official documentation
                </Link>
              </p>

              <small>
                Retrieval similarity:{" "}
                {source.score ?? "N/A"} ·{" "}
                {source.retrieved_at || ""}
              </small>

              <p className="quote">
                {source.content}
              </p>
            </details>
          ))}

          {!sources.length && (
            <p>No evidence retrieved.</p>
          )}
        </div>
      ) : tab === "Trace" ? (
        <div className="panel">
          <ol>
            {(r.workflow_trace || []).map(
              (step, index) => (
                <li key={index}>{step}</li>
              )
            )}
          </ol>
        </div>
      ) : (

        
        /* CLAIMS AND VERIFICATION */

        <div className="stack">
          {[...visible]
            .sort(
              (a, b) =>
                Number(b.status === "SUPPORTED") -
                Number(a.status === "SUPPORTED")
            )
            .map((claim, index) => (
              <article
                className="panel claim"
                key={index}
              >
                <div className="inline">
                  <Badge status={claim.status} />

                  <small>
                    {label(claim.category)}
                  </small>
                </div>

                <p className="statement">
                  {claim.statement}
                </p>

                {claim.status !== "SUPPORTED" && (
                  <small className="warning">
                    Do not rely on this claim without
                    further verification.
                  </small>
                )}

                <details>
                  <summary>
                    Evidence and verification
                  </summary>

                  <p>{claim.reason}</p>

                  {(claim.evidence || []).map(
                    (evidence, evidenceIndex) => {
                      const source = sources.find(
                        (item) =>
                          item.source_id ===
                          evidence.source_id
                      );

                      return (
                        <div
                          className="citation"
                          key={evidenceIndex}
                        >
                          <strong>
                            {evidence.source_id}
                          </strong>

                          <blockquote>
                            {evidence.quote}
                          </blockquote>

                          {source ? (
                            <Link
                              url={source.source_url}
                            >
                              {source.title}
                            </Link>
                          ) : (
                            <small>
                              Source unavailable
                            </small>
                          )}
                        </div>
                      );
                    }
                  )}
                </details>
              </article>
            ))}

          {!visible.length && (
            <div className="panel">
              No claims available in this section.
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ==========================================
// MAIN APPLICATION
// ==========================================

export default function App() {
  const [page, setPage] = useState("Overview");

  const [providers, setProviders] = useState([]);

  const [guideLibrary, setGuideLibrary] = useState([]);

  const [health, setHealth] = useState("Checking");

  const [llm, setLlm] = useState(null);

  const [query, setQuery] = useState("");

  const [provider, setProvider] = useState("");

  const [question, setQuestion] = useState("");

  const [mode, setMode] = useState("guide");

  const [refresh, setRefresh] = useState(false);

  const [busy, setBusy] = useState(false);

  const [error, setError] = useState("");

  const [report, setReport] = useState(null);
  

  const [history, setHistory] = useState(
    readHistory
  );

  const [mobile, setMobile] = useState(false);

  const controller = useRef(null);

  const running = useRef(false);

  // ========================================
  // LOAD BACKEND SERVICES
  // ========================================

  async function load() {
    setHealth("Checking");

    const results = await Promise.allSettled([
      request("/api/health"),
      request("/api/providers"),
      request("/api/llm-status"),
    ]);

    setHealth(
      results[0].status === "fulfilled"
        ? "Online"
        : "Offline"
    );

    if (
      results[1].status === "fulfilled" &&
      Array.isArray(results[1].value)
    ) {
      setProviders(results[1].value);
    }

    setLlm(
      results[2].status === "fulfilled"
        ? results[2].value
        : null
    );
  }

  useEffect(() => {
    load();

    return () => controller.current?.abort();
  }, []);


  
useEffect(() => {
  let active = true;

  fetch(`${API}/api/guides`)
    .then((response) => {
      if (!response.ok) {
        throw new Error("Library unavailable");
      }
      return response.json();
    })
    .then((data) => {
      if (active && Array.isArray(data)) {
        setGuideLibrary(data);
      }
    })
    .catch(() => {});

  return () => {
    active = false;
  };
}, []);


  // ========================================
  // NAVIGATION
  // ========================================

  function navigate(nextPage) {
    setPage(nextPage);
    setMobile(false);
  }

  function start(name) {
    setProvider(name);
    setReport(null);
    setError("");
    setMode("guide");

    navigate("Live research");
  }

  // ========================================
  // EXECUTE RESEARCH WORKFLOW
  // ========================================

      
    async function run(event) {
      event.preventDefault();

      if (running.current) return;

      const name = provider.trim();

      const researchQuestion =
        mode === "guide"
          ? GUIDE
          : question.trim();

      if (!name || !researchQuestion) return;

      running.current = true;

      setBusy(true);
      setError("");
      setReport(null);

      const abortController = new AbortController();

      controller.current = abortController;

      try {
        const payload = await request(
          "/api/integrations/research",
          {
            method: "POST",

            headers: {
              "Content-Type": "application/json",
            },

            body: JSON.stringify({
              provider: name,
              question: researchQuestion,
              force_refresh: refresh,
              prefer_cache: true,
            }),

            signal: abortController.signal,
          }
        );

        const enrichedReport = {
          ...payload.report,
          assessment: payload.assessment,
          origin: payload.origin,
          freshness: payload.freshness,
          cache_hit: payload.cache_hit,
          guide_metadata: payload.metadata,
        };

        if (
          !Array.isArray(enrichedReport.claims) ||
          typeof enrichedReport.provider !== "string"
        ) {
          throw new Error("Invalid research response.");
        }

        setReport(enrichedReport);

        setHistory((oldHistory) => {
          const nextHistory = [
            enrichedReport,
            ...oldHistory,
          ].slice(0, 20);

          try {
            localStorage.setItem(
              "apm-reports-v1",
              JSON.stringify(nextHistory)
            );
          } catch {
            // Research remains available in memory.
          }

          return nextHistory;
        });

      } catch (err) {
        setError(
          err.name === "AbortError"
            ? "Request cancelled in browser. Backend processing may continue."
            : err.message || "Research failed."
        );

      } finally {
        running.current = false;
        setBusy(false);
        controller.current = null;
      }
    }


  // ========================================
  // PROVIDER SEARCH
  // ========================================

  const filtered = providers.filter((item) =>
    [
      item.name,
      item.category,
      item.description,
    ]
      .join(" ")
      .toLowerCase()
      .includes(query.toLowerCase())
  );

  // ========================================
  // APPLICATION LAYOUT
  // ========================================

  return (
    <div className="shell">
      {/* SIDEBAR */}

      <aside
        className={
          mobile ? "sidebar open" : "sidebar"
        }
      >
        <div className="brand">
          <span className="brand-icon">
            <Workflow />
          </span>

          <div>
            <strong>APM Integrations</strong>

            <small>OAuth intelligence</small>
          </div>
        </div>

        <div className="eyebrow nav-label">
          WORKSPACE
        </div>

        <nav>
          {NAV.map(([item, Icon]) => (
            <button
              key={item}
              className={
                page === item ? "selected" : ""
              }
              onClick={() => navigate(item)}
            >
              <Icon size={18} />

              {item}
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          <span
            className={
              "dot " + health.toLowerCase()
            }
          />

          {health === "Online"
            ? "Backend online"
            : health === "Offline"
            ? "Backend offline"
            : "Checking backend"}

          <small>
            Documentation research · v0.4
          </small>
        </div>
      </aside>

      {/* MAIN CONTENT */}

      <main>
        <header>
          <button
            className="menu secondary"
            aria-label="Toggle navigation"
            onClick={() => setMobile(!mobile)}
          >
            {mobile ? <X /> : <Menu />}
          </button>

          <span className="muted">
            Workspace / {page}
          </span>

          <span className="header-status">
            <span
              className={
                "dot " + health.toLowerCase()
              }
            />

            {health}
          </span>
        </header>

        <div className="content">
          {/* OVERVIEW AND INTEGRATIONS */}

          {(page === "Overview" ||
            page === "Integrations") && (
            <>
              <div className="hero">
                <div className="eyebrow">
                  BUILD WITH CONFIDENCE
                </div>

                <h1>
                  {page === "Overview"
                    ? "Connect applications with confidence."
                    : "Integration library"}
                </h1>

                <p>
                  Understand OAuth setup, permissions
                  and approval requirements before
                  building your AI agent integration.
                </p>

                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => start(query.trim())}
                >
                  Research an application

                  <ArrowRight size={17} />
                </button>
              </div>

              {/* DASHBOARD METRICS */}

              {page === "Overview" && (
                <div className="metrics">
                  {[
                    [
                      Database,
                      "Library entries",
                      providers.length,
                    ],
                    [
                      Activity,
                      "Backend",
                      health,
                    ],
                    [
                      Bot,
                      "Model key",
                      llm?.configured
                        ? "Configured"
                        : "Unknown",
                    ],
                    [
                      History,
                      "Local reports",
                      history.length,
                    ],
                  ].map(([Icon, name, value]) => (
                    <div
                      className="panel"
                      key={name}
                    >
                      <Icon size={20} />

                      <small>{name}</small>

                      <h3>{value}</h3>
                    </div>
                  ))}
                </div>
              )}

              {/* INTEGRATION LIBRARY */}

              <div className="section-head">
                <div>
                  <h2>Explore integrations</h2>

                  <p>
                    Documentation entries from the
                    backend library.
                  </p>
                </div>
              </div>

              <label className="search">
                <Search size={19} />

                <input
                  value={query}
                  onChange={(event) =>
                    setQuery(event.target.value)
                  }
                  placeholder="Search applications, categories..."
                  aria-label="Search integrations"
                />
              </label>

              <div className="library">
                {filtered.map((item) => (
                  <article
                    className="panel provider"
                    key={item.id || item.name}
                  >
                    <div className="provider-icon">
                      <BookOpen size={23} />
                    </div>

                    
                        <small>{item.category}</small>

                        <h3>{item.name}</h3>

                        {guideLibrary.some(
                          (guide) =>
                            guide.name === item.name &&
                            guide.guide_available
                        ) && (
                          <span className="assessment-origin">
                            Prebuilt guide available
                          </span>
                        )}

                        <p>{item.description}</p>


                    <Link
                      url={item.documentation_url}
                    >
                      Documentation
                    </Link>

                    <button
                      className="secondary"
                      disabled={busy}
                      onClick={() => start(item.name)}
                    >
                      Generate guide

                      <ArrowRight size={16} />
                    </button>
                  </article>
                ))}
              </div>

              {!filtered.length && (
                <div className="panel">
                  <p>
                    {health === "Offline"
                      ? "Backend unavailable. Start FastAPI and retry."
                      : "No matching library entries."}
                  </p>

                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() =>
                      start(query.trim())
                    }
                  >
                    Research a new provider
                  </button>
                </div>
              )}
            </>
          )}

          {/* LIVE RESEARCH PAGE */}

          {page === "Live research" && (
            <>
              <h1>Live research</h1>

              <p className="muted">
                Generate an evidence-grounded OAuth
                report.
              </p>

              <form
                className="panel research-form"
                onSubmit={run}
              >
                <label>
                  Application

                  <input
                    required
                    maxLength={100}
                    value={provider}
                    onChange={(event) =>
                      setProvider(event.target.value)
                    }
                    placeholder="e.g. Slack, Asana"
                    disabled={busy}
                  />
                </label>

                <div className="tabs">
                  <button
                    type="button"
                    disabled={busy}
                    className={
                      mode === "guide"
                        ? "active"
                        : ""
                    }
                    onClick={() => setMode("guide")}
                  >
                    Complete guide
                  </button>

                  <button
                    type="button"
                    disabled={busy}
                    className={
                      mode === "focused"
                        ? "active"
                        : ""
                    }
                    onClick={() =>
                      setMode("focused")
                    }
                  >
                    Focused question
                  </button>
                </div>

                {mode === "focused" && (
                  <label>
                    Question

                    <textarea
                      required
                      maxLength={2000}
                      value={question}
                      onChange={(event) =>
                        setQuestion(
                          event.target.value
                        )
                      }
                      disabled={busy}
                      placeholder="What permissions does this integration need?"
                    />
                  </label>
                )}

                <label className="check">
                  <input
                    type="checkbox"
                    checked={refresh}
                    disabled={busy}
                    onChange={(event) =>
                      setRefresh(
                        event.target.checked
                      )
                    }
                  />

                  Refresh official documentation
                </label>

                <div className="inline">
                  <button
                    className="primary"
                    type="submit"
                    disabled={
                      busy ||
                      !provider.trim() ||
                      (mode === "focused" &&
                        !question.trim())
                    }
                  >
                    {busy ? (
                      <LoaderCircle
                        className="spin"
                        size={17}
                      />
                    ) : (
                      <Search size={17} />
                    )}

                    {busy
                      ? "Researching…"
                      : "Generate report"}
                  </button>

                  {busy && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() =>
                        controller.current?.abort()
                      }
                    >
                      Cancel request
                    </button>
                  )}
                </div>
              </form>

              {/* LOADING STATE */}

              {busy && (
                <div
                  role="status"
                  className="notice"
                >
                  <LoaderCircle className="spin" />

                  Research is running. Discovery,
                  generation and verification may take
                  several minutes. No live stage
                  progress is available.
                </div>
              )}

              {/* ERROR STATE */}

              {error && (
                <div
                  role="alert"
                  className="notice warning"
                >
                  <AlertCircle />

                  {error}
                </div>
              )}

              {/* GENERATED REPORT */}

              {report && (
                <Report
                  key={`${report.provider}-${report.generated_at}`}
                  report={report}
                />
              )}
            </>
          )}

          {/* RESEARCH HISTORY PAGE */}

          {page === "History" && (
            <>
              <div className="section-head">
                <div>
                  <h1>Research history</h1>

                  <p>
                    Last 20 reports saved in this
                    browser only.
                  </p>
                </div>

                <button
                  className="secondary"
                  onClick={() => {
                    if (
                      window.confirm(
                        "Clear local research history?"
                      )
                    ) {
                      setHistory([]);

                      try {
                        localStorage.removeItem(
                          "apm-reports-v1"
                        );
                      } catch {
                        // Ignore storage errors.
                      }
                    }
                  }}
                >
                  Clear history
                </button>
              </div>

              <div className="stack">
                {history.map((item, index) => (
                  <button
                    className="panel history-row"
                    key={index}
                    disabled={busy}
                    onClick={() => {
                      setReport(item);
                      setProvider(item.provider);
                      setError("");

                      navigate("Live research");
                    }}
                  >
                    <div>
                      <strong>
                        {label(item.provider)}
                      </strong>

                      <p>{item.question}</p>

                      <small>
                        {item.generated_at
                          ? new Date(
                              item.generated_at
                            ).toLocaleString()
                          : ""}
                      </small>
                    </div>

                    <Badge status={item.status} />

                    <ArrowRight size={18} />
                  </button>
                ))}

                {!history.length && (
                  <p>No saved reports yet.</p>
                )}
              </div>
            </>
          )}

          {/* MCP TOOLS PAGE */}

          {page === "MCP tools" && (
            <>
              <h1>MCP tools</h1>

              <p>
                Connect a local MCP client using stdio.
                This browser does not invoke MCP
                directly.
              </p>

              <div className="panel">
                <h3>
                  Start from the backend directory
                </h3>

                <pre>
                  python -m app.mcp_server
                </pre>

                <p>
                  For MCP Inspector, run{" "}
                  <code>
                    npx -y @modelcontextprotocol/inspector
                  </code>{" "}
                  from backend and configure the
                  virtual environment Python executable
                  with arguments{" "}
                  <code>-m app.mcp_server</code>.
                </p>
              </div>

              <div className="stack">
                {[
                  [
                    "search_integrations",
                    "Search library metadata",
                  ],
                  [
                    "get_oauth_guide",
                    "Generate a complete guide",
                  ],
                  [
                    "search_documentation",
                    "Retrieve indexed evidence",
                  ],
                  [
                    "discover_provider",
                    "Discover official sources",
                  ],
                  [
                    "research_provider",
                    "Run the research workflow",
                  ],
                ].map(([name, description]) => (
                  <div
                    className="panel"
                    key={name}
                  >
                    <strong>{name}</strong>

                    <p>{description}</p>
                  </div>
                ))}
              </div>
            </>
          )}

          {/* SYSTEM STATUS PAGE */}

          {page === "System status" && (
            <>
              <div className="section-head">
                <h1>System status</h1>

                <button
                  className="secondary"
                  onClick={load}
                >
                  Refresh
                </button>
              </div>

              <div className="panel">
                <p>Backend: {health}</p>

                <p>API: {API}</p>

                <p>
                  Model: {llm?.model || "Unknown"}
                </p>

                <p>
                  API key configured:{" "}
                  {llm
                    ? String(
                        Boolean(llm.configured)
                      )
                    : "Unknown"}
                </p>

                <p>
                  Configuration does not prove model
                  availability or quota.
                </p>

                <p>
                  <a
                    href={`${API}/docs`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open FastAPI documentation

                    <ExternalLink size={14} />
                  </a>
                </p>
              </div>
            </>
          )}
        </div>

        {/* FOOTER */}

        <footer>
          APM Integrations · Evidence first · No real
          OAuth installation performed
        </footer>
      </main>
    </div>
  );
}
