import React from "react";

function formatLabel(value) {
  return String(value)
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase());
}

function Value({ value }) {
  if (value === null || value === undefined) {
    return <span>Unknown</span>;
  }

  if (typeof value === "boolean") {
    return <span>{value ? "Yes" : "No"}</span>;
  }

  if (Array.isArray(value)) {
    if (!value.length) {
      return <span>Not established</span>;
    }

    return (
      <ul className="assessment-list">
        {value.map((item, index) => (
          <li key={index}>
            <Value value={item} />
          </li>
        ))}
      </ul>
    );
  }

  if (typeof value === "object") {
    return (
      <div className="assessment-fields">
        {Object.entries(value).map(([key, item]) => (
          <div className="assessment-field" key={key}>
            <span className="assessment-label">
              {formatLabel(key)}
            </span>
            <Value value={item} />
          </div>
        ))}
      </div>
    );
  }

  return <span>{String(value)}</span>;
}

export default function Assessment({
  assessment,
  origin,
  freshness,
}) {
  if (!assessment) return null;

  const sections = [
    ["Integration difficulty", assessment.difficulty],
    ["Engineering effort", assessment.engineering_effort],
    ["Approval requirements", assessment.approval],
    ["Agent capabilities", assessment.agent_access],
    ["Limitations", assessment.limitations],
  ];

  return (
    <section className="assessment-panel">
      <div className="assessment-heading">
        <div>
          <h2>Integration assessment</h2>
          <p>
            Evidence-grounded requirements and
            engineering estimates.
          </p>
        </div>

        <span className="assessment-origin">
          {origin === "prebuilt"
            ? "Prebuilt guide"
            : "Live research"}
        </span>
      </div>

      {freshness?.is_stale && (
        <div className="assessment-warning">
          This guide exceeds its cache age threshold.
          Refresh is recommended.
        </div>
      )}

      <div className="assessment-warning">
        Engineering estimates are planning assumptions,
        not provider guarantees. Documentation research
        does not establish successful OAuth installation.
      </div>

      <div className="assessment-grid">
        {sections.map(([title, value]) => (
          <article
            className="assessment-card"
            key={title}
          >
            <h3>{title}</h3>
            <Value value={value} />
          </article>
        ))}
      </div>
    </section>
  );
}