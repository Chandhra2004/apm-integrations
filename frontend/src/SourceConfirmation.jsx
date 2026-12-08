import { useState } from 'react';
import { safeUrl } from './reportUtils.js';

export default function SourceConfirmation({ candidates, enabled, busy, onConfirm }) {
  const [selected, setSelected] = useState([]);
  const [consent, setConsent] = useState(false);
  const [input, setInput] = useState('');
  const [manualSources, setManualSources] = useState([]);
  const sources = new Map(candidates.flatMap((candidate) => {
    const url = safeUrl(candidate.url || candidate.href);
    return url ? [[url, candidate.title || url]] : [];
  }));
  for (const url of manualSources) sources.set(url, sources.get(url) || 'Documentation provided by you');
  const manualUrl = safeUrl(input.trim());

  return (
    <section className="panel source-confirmation" aria-labelledby="source-confirmation-title">
      <h2 id="source-confirmation-title">Review documentation sources</h2>
      <p>Open each page and check that it belongs to the provider. Approval applies to the exact URL in this session and leaves the public guide library unchanged.</p>
      {!enabled && <p role="status">This deployment has private-source research disabled.</p>}
      {[...sources].map(([url, title]) => (
        <div className="source-option" key={url}>
          <input
            type="checkbox"
            aria-label={`Approve ${url}`}
            checked={selected.includes(url)}
            disabled={!enabled || busy || (!selected.includes(url) && selected.length >= 10)}
            onChange={(event) => setSelected(event.target.checked
              ? [...selected, url]
              : selected.filter((item) => item !== url))}
          />
          <div><a href={url} target="_blank" rel="noreferrer">{title}</a><small>{url}</small></div>
        </div>
      ))}
      {!sources.size && <p>Add an OAuth documentation URL or search again using the provider’s product name.</p>}
      {enabled && (
        <>
          <label className="source-url-input">
            Documentation URL
            <input type="url" maxLength={2048} value={input} disabled={busy}
              placeholder="https://provider.example/developers/oauth"
              onChange={(event) => setInput(event.target.value)} />
          </label>
          <button className="secondary" type="button" disabled={!manualUrl || sources.has(manualUrl) || busy || manualSources.length >= 10}
            onClick={() => { setManualSources([...manualSources, manualUrl]); setInput(''); }}>
            Add URL for review
          </button>
          <label className="check">
            <input type="checkbox" checked={consent} disabled={busy} onChange={(event) => setConsent(event.target.checked)} />
            I agree to send excerpts from the selected pages to the configured model for this research.
          </label>
          <button className="primary" type="button" disabled={busy || !consent || !selected.length} onClick={() => onConfirm(selected)}>
            Approve sources and continue
          </button>
        </>
      )}
    </section>
  );
}
