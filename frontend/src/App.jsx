
import { useEffect, useState } from "react";
import { Search, Database, Activity, ExternalLink, Bot } from "lucide-react";
import "./App.css";

const API = "http://localhost:8000";

function App() {
  const [providers, setProviders] = useState([]);
  const [query, setQuery] = useState("");
  const [health, setHealth] = useState("Checking...");
  const [llm, setLlm] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function loadProviders(search = "") {
    try {
      setError("");
      const response = await fetch(
        `${API}/api/providers?search=${encodeURIComponent(search)}`
      );

      if (!response.ok) throw new Error("Could not load providers");

      const data = await response.json();
      setProviders(data);
    } catch (err) {
      setError(err.message);
    }
  }

  async function checkServices() {
    try {
      const [healthResponse, llmResponse] = await Promise.all([
        fetch(`${API}/api/health`),
        fetch(`${API}/api/llm-status`)
      ]);

      if (!healthResponse.ok || !llmResponse.ok) {
        throw new Error("Backend unavailable");
      }

      const healthData = await healthResponse.json();
      const llmData = await llmResponse.json();

      setHealth(healthData.status);
      setLlm(llmData);
    } catch {
      setHealth("offline");
      setLlm(null);
    }
  }

  async function testNemotron() {
    setLoading(true);
    setError("");

    try {
      const response = await fetch(`${API}/api/test-llm`, {
        method: "POST"
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Nemotron test failed");
      }

      alert(data.model_response);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadProviders();
    checkServices();
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => loadProviders(query), 300);
    return () => clearTimeout(timer);
  }, [query]);

  return (
    <main className="app">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon"><Bot size={23} /></div>
          <div>
            <h1>APM Integrations</h1>
            <p>OAuth intelligence for AI agents</p>
          </div>
        </div>

        <div className="status">
          <span className={`dot ${health === "healthy" ? "online" : ""}`} />
          API: {health}
        </div>
      </header>

      <section className="hero">
        <span className="eyebrow">INTEGRATION KNOWLEDGE BASE</span>
        <h2>Connect your AI agents<br />to the tools they use.</h2>
        <p>
          Explore OAuth setup requirements, permissions, approval
          processes and integration documentation.
        </p>

        <div className="search">
          <Search size={20} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search Slack, GitHub, Google Drive..."
          />
        </div>
      </section>

      <section className="stats">
        <div className="stat-card">
          <Database size={21} />
          <div>
            <strong>{providers.length}</strong>
            <span>Available providers</span>
          </div>
        </div>

        <div className="stat-card">
          <Activity size={21} />
          <div>
            <strong>{health === "healthy" ? "Online" : "Offline"}</strong>
            <span>Backend status</span>
          </div>
        </div>

        <div className="stat-card">
          <Bot size={21} />
          <div>
            <strong>{llm?.configured ? "Configured" : "Not configured"}</strong>
            <span>Nemotron API key</span>
          </div>
        </div>
      </section>

      <section className="section-heading">
        <div>
          <h3>Integration library</h3>
          <p>Provider documentation entry points</p>
        </div>

        <button
          className="test-button"
          onClick={testNemotron}
          disabled={loading || !llm?.configured}
        >
          {loading ? "Testing..." : "Test Nemotron"}
        </button>
      </section>

      {error && <div className="error">{error}</div>}

      <section className="provider-grid">
        {providers.map((provider) => (
          <article className="provider-card" key={provider.id}>
            <div className="provider-top">
              <div className="provider-icon">
                {provider.name.slice(0, 1)}
              </div>
              <span className="category">{provider.category}</span>
            </div>

            <h4>{provider.name}</h4>
            <p>{provider.description}</p>

            <a
              href={provider.documentation_url}
              target="_blank"
              rel="noreferrer"
            >
              Official documentation <ExternalLink size={14} />
            </a>
          </article>
        ))}
      </section>

      {providers.length === 0 && !error && (
        <p className="empty">No matching providers found.</p>
      )}

      <footer>
        APM Integrations · Built for AI agent developers
      </footer>
    </main>
  );
}

export default App;