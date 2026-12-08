
import { useEffect, useState, useRef } from "react";
import Assessment from "./Assessment.jsx";
import SourceConfirmation from "./SourceConfirmation.jsx";
import { guideMarkdown, isPublicReport, providerFromInput, reportPlanning, safeUrl } from "./reportUtils.js";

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
  import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://localhost:8000" : "")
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

async function request(path, options = {}) {
  const response = await fetch(
    API + path,
    options
  );

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const error = new Error(typeof body?.detail === "string"
      ? body.detail : `Backend request failed (${response.status}).`);
    error.status = response.status;
    throw error;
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
            isPublicReport(report) &&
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

function Report({ report: r, onEndSession, onResearch, busy }) {
  const [tab, setTab] = useState("All");

  const sources = r.sources || [];
  const claims = r.claims || [];
  const v = r.verification_summary || {};
  const planning = reportPlanning(r);

  const visible =
    tab === "All"
      ? claims
      : claims.filter((claim) =>
          GROUPS.find(
            (group) => group[0] === tab
          )?.[1].includes(claim.category)
        );

  function exportReport(markdown = false) {
    const url = URL.createObjectURL(new Blob(
      [markdown ? guideMarkdown(r) : JSON.stringify(r, null, 2)],
      { type: markdown ? "text/markdown" : "application/json" },
    ));

    const anchor = document.createElement("a");

    anchor.href = url;

    anchor.download = `${r.provider.replace(
      /[^a-z0-9-]/gi,
      "-"
    )}-oauth-report.${markdown ? "md" : "json"}`;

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
            {r.cache_hit ? "PREBUILT GUIDE" : "LIVE RESEARCH"}
          </div>

          <h2>{r.guide_metadata?.display_name || label(r.provider)}</h2>

          <p>{r.guide_scope || r.question}</p>
        </div>

        {isPublicReport(r) ? (
          <div className="inline">
            {r.cache_hit && (
              <a className="secondary" href={`?guide=${encodeURIComponent(r.guideSlug)}`}>Shareable guide link</a>
            )}
            {r.cache_hit && <button className="secondary" disabled={busy} onClick={onResearch}>Research current docs</button>}
            <button className="secondary" onClick={() => exportReport(true)}><Download size={16} /> Export Markdown</button>
            <button className="secondary" onClick={() => exportReport()}><Download size={16} /> Export JSON</button>
          </div>
        ) : (
          <button className="secondary" onClick={onEndSession}>End private session</button>
        )}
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
        {r.privateSession && <p className="notice">Private report · Available in this tab until the session ends.</p>}
      {r.status === "partial" && <p className="notice">Partial guide. The steps below use verified findings. Check open requirements before relying on the guide for launch.</p>}
      {/* REPORT METRICS */}

      <div className="metrics">
        <div className="panel">
          <small>Difficulty · heuristic</small>
          <h3>{planning.difficulty}</h3>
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
            {v.supported ?? v.supported_claims ?? 0}/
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
          <p>{planning.setup}</p>
        </div>

        <div className="panel">
          <h3>Approval estimate</h3>
          <p>{r.approval_estimate || "Unknown"}</p>
        </div>
      </div>

      {!!r.implementation_steps?.length && (
        <section className="panel">
          <h3>Implementation steps</h3>
          <ol className="assessment-list">
            {r.implementation_steps.map((step) => (
              <li key={step.title}>
                <strong>{step.title}</strong>
                <p>{step.detail} <Link url={step.url}>Documentation</Link></p>
              </li>
            ))}
          </ol>
        </section>
      )}

      {!!r.next_checks?.length && (
        <section className="panel">
          <h3>What to verify next</h3>
          <ul className="assessment-list">
            {r.next_checks.map((check) => <li key={check}>{check}</li>)}
          </ul>
        </section>
      )}

      <p className="notice">
        <ShieldCheck size={18} />

        {r.testing_status ||
          "Documentation research only."}

        {" Unsupported claims are not implementation instructions."}
      </p>

      {r.assessment && (
        <details className="panel">
          <summary>View integration assessment</summary>
          <Assessment assessment={r.assessment} origin={r.origin} freshness={r.freshness} />
        </details>
      )}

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

function enrichReport(payload, privateSession = false, researchRequest = null) {
  return {
    ...payload.report,
    assessment: payload.assessment,
    origin: payload.origin,
    freshness: payload.freshness,
    cache_hit: payload.cache_hit,
    guide_metadata: payload.metadata,
    guideSlug: payload.metadata?.slug || payload.provider || payload.report?.provider,
    sourceConfirmation: payload.source_confirmation,
    privateSession,
    researchRequest,
  };
}

async function loadDashboard() {
  const [health, providers, llm, status] = await Promise.allSettled([
    request("/api/health"), request("/api/providers"),
    request("/api/llm-status"), request("/api/system/status"),
  ]);
  return {
    health: health.status === "fulfilled" ? "Online" : "Offline",
    providers: Array.isArray(providers.value) ? providers.value : null,
    llm: llm.value || null,
    privateResearchEnabled: status.value?.security?.session_source_research_enabled === true,
  };
}

export default function App() {
  const [sharedGuide] = useState(() => new URLSearchParams(window.location.search).get("guide"));
  const [page, setPage] = useState(sharedGuide ? "Live research" : "Overview");
  const [showResearchForm, setShowResearchForm] = useState(!sharedGuide);
  const session = useRef(null);

  const [dashboard, setDashboard] = useState({ health: "Checking" });
  const { providers = [], health, llm, privateResearchEnabled } = dashboard;

  const [guideLibrary, setGuideLibrary] = useState([]);

  const [query, setQuery] = useState("");

  const [provider, setProvider] = useState("");

  const [question, setQuestion] = useState("");

  const [mode, setMode] = useState("guide");

  const [refresh, setRefresh] = useState(false);

  const [busy, setBusy] = useState(Boolean(sharedGuide));

  const [error, setError] = useState("");

  const [report, setReport] = useState(null);
  

  const [history, setHistory] = useState(
    readHistory
  );

  const [mobile, setMobile] = useState(false);

  const controller = useRef(null);

  const running = useRef(Boolean(sharedGuide));

  // ========================================
  // LOAD BACKEND SERVICES
  // ========================================

  useEffect(() => {
    const sharedRequest = new AbortController();
    loadDashboard().then((next) => {
      if (!sharedRequest.signal.aborted) setDashboard({ ...next, providers: next.providers || [] });
    });
    if (sharedGuide) {
      controller.current = sharedRequest;
      request(`/api/guides/${encodeURIComponent(sharedGuide)}`, { signal: sharedRequest.signal })
        .then((payload) => {
          if (sharedRequest.signal.aborted) return;
          setProvider(payload.metadata?.display_name || sharedGuide);
          setReport(enrichReport(payload));
        })
        .catch((error) => { if (error.name !== "AbortError") setError(error.message); })
        .finally(() => {
          if (controller.current === sharedRequest) {
            controller.current = null;
            running.current = false;
            setBusy(false);
          }
        });
    }
    return () => {
      sharedRequest.abort();
      controller.current?.abort();
    };
  }, [sharedGuide]);


  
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
    setShowResearchForm(true);
    setProvider(name);
    setReport(null);
    setError("");
    setMode("guide");

    navigate("Live research");
  }

  // ========================================
  // EXECUTE RESEARCH WORKFLOW
  // ========================================

      
    async function endSession() {
      if (running.current || !session.current) return;
      const token = session.current.token;
      running.current = true;
      setBusy(true);
      setError("");
      try {
        await request("/api/sessions/me", { method: "DELETE", headers: { Authorization: `Bearer ${token}` } });
        session.current = null;
        setReport(null);
      } catch (error) {
        if (error.status === 401) {
          session.current = null;
          setReport(null);
        } else setError(error.message);
      } finally {
        running.current = false;
        setBusy(false);
      }
    }

    async function run(event, approvedUrls = [], freshProvider = null) {
      event?.preventDefault();
      if (running.current) return;

      let name;
      try {
        name = approvedUrls.length ? report.provider : providerFromInput(freshProvider ?? provider);
      } catch (error) {
        setError(error.message);
        return;
      }

      const researchQuestion = approvedUrls.length
        ? report.researchRequest?.question || report.question
        : freshProvider || mode === "guide"
          ? GUIDE
          : question.trim();
      const forceRefresh = approvedUrls.length ? Boolean(report.researchRequest?.forceRefresh) : Boolean(freshProvider || refresh);

      if (!name || !researchQuestion) return;

      running.current = true;

      setBusy(true);
      setError("");
      const previousReport = report;
      if (!approvedUrls.length) setReport(null);

      const abortController = new AbortController();

      controller.current = abortController;

      try {
        let token;
        if (approvedUrls.length) {
          if (!session.current || session.current.provider !== name) {
            const issued = await request("/api/sessions", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: "{}",
              signal: abortController.signal,
            });
            session.current = { token: issued.session_id, provider: name };
          }
          token = session.current.token;
          const confirmed = await request("/api/sources/confirm", {
            method: "POST",
            headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
            body: JSON.stringify({ provider: name, urls: approvedUrls, acknowledge_external_processing: true }),
            signal: abortController.signal,
          });
          if (!confirmed.result?.confirmed_count) {
            throw new Error(confirmed.result?.failed_sources?.[0]?.error || "No selected sources could be approved.");
          }
        }

        let payload;
        if (!token && mode === "guide" && !forceRefresh) {
          try {
            payload = await request(`/api/guides/${encodeURIComponent(name)}`, { signal: abortController.signal });
          } catch (error) {
            if (error.status !== 404) throw error;
          }
        }
        if (!payload) {
          payload = await request("/api/integrations/research", {
            method: "POST",

            headers: {
              "Content-Type": "application/json",
              ...(token ? { Authorization: `Bearer ${token}` } : {}),
            },

            body: JSON.stringify({
              provider: name,
              question: researchQuestion,
              force_refresh: forceRefresh,
              prefer_cache: !token,
              acknowledge_external_processing: Boolean(token),
            }),

            signal: abortController.signal,
          });
        }

        const enrichedReport = enrichReport(payload, Boolean(token), { question: researchQuestion, forceRefresh });

        if (
          !Array.isArray(enrichedReport.claims) ||
          typeof enrichedReport.provider !== "string"
        ) {
          throw new Error("Invalid research response.");
        }

        setReport(enrichedReport);

        if (!isPublicReport(enrichedReport)) return;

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
        if (err.status === 401) session.current = null;
        if (approvedUrls.length) setReport(previousReport);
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

  const sourceReview = report && (
    report.sourceConfirmation?.available ||
    ["source_confirmation_required", "insufficient_evidence"].includes(report.status) ||
    (report.status === "partial" && report.next_checks?.length > 0)
  ) && (
    <SourceConfirmation
      key={`sources-${report.provider}-${report.generated_at}`}
      candidates={report.sourceConfirmation?.candidates || []}
      enabled={privateResearchEnabled}
      busy={busy}
      onConfirm={(urls) => run(null, urls)}
    />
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
                  Find out what it takes to register an OAuth app, request permissions, and launch your integration.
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

              {page === "Overview" && <p className="muted">
                With your own OAuth app, you register the client once and each user authorizes their own account.
                A managed OAuth app can handle registration and credentials for supported providers.{" "}
                <Link url="https://docs.composio.dev/toolkits/managed-auth">Check managed OAuth availability</Link>
              </p>}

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
                {filtered.map((item) => {
                  const guide = guideLibrary.find((entry) => entry.display_name === item.name && entry.available);
                  return (
                  <article
                    className="panel provider"
                    key={item.id || item.name}
                  >
                    <div className="provider-icon">
                      <BookOpen size={23} />
                    </div>

                    
                        <small>{item.category}</small>

                        <h3>{item.name}</h3>

                        {guide && (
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

                    {guide ? (
                        <a className="secondary" href={`?guide=${encodeURIComponent(guide.slug)}`}>
                          Open guide <ArrowRight size={16} />
                        </a>
                      ) : (
                        <button className="secondary" disabled={busy} onClick={() => start(item.name)}>
                          Research app <ArrowRight size={16} />
                        </button>
                      )}
                  </article>
                  );
                })}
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
              {showResearchForm ? (
              <>
                <h1>Live research</h1>
                <p className="muted">Generate an evidence-grounded OAuth report.</p>
                <form className="panel research-form" onSubmit={run}>
                <label>
                  Application name or website

                  <input
                    required
                    maxLength={2048}
                    value={provider}
                    onChange={(event) =>
                      setProvider(event.target.value)
                    }
                    placeholder="e.g. Slack or asana.com"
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
              </>
              ) : (
                <button className="secondary" disabled={busy} onClick={() => start("")}>Research an application</button>
              )}

              {/* LOADING STATE */}

              {busy && (
                <div
                  role="status"
                  className="notice"
                >
                  <LoaderCircle className="spin" />

                  {showResearchForm
                    ? "Research is running. Discovery, generation and verification may take several minutes."
                    : "Loading guide…"}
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

              {!report?.implementation_steps?.length && sourceReview}
              {report && (
                <Report
                  key={`report-${report.provider}-${report.generated_at}`}
                  report={report}
                  onEndSession={endSession}
                  busy={busy}
                  onResearch={() => {
                    setShowResearchForm(true);
                    setProvider(report.provider);
                    setMode("guide");
                    run(null, [], report.provider);
                  }}
                />
              )}
              {!!report?.implementation_steps?.length && sourceReview}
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
                  onClick={() => loadDashboard().then((next) => setDashboard((previous) => ({
                    ...next, providers: next.providers || previous.providers || [],
                  })))}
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
