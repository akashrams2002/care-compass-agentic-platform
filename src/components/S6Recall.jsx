import { useEffect, useState } from 'react'
import { BookOpenCheck, Search } from 'lucide-react'
const noop = () => {}

async function readBody(response) { try { return await response.json() } catch { return {} } }
function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail)
  return body?.error || body?.message || fallback
}

export default function S6Recall({ apiBase, apiFetch, onStateChange = noop }) {
  const [scopes, setScopes] = useState([])
  const [scopeLoading, setScopeLoading] = useState(true)
  const [scopeError, setScopeError] = useState('')
  const [stateLabel, setStateLabel] = useState('Not yet run')
  const [selected, setSelected] = useState([])
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [response, setResponse] = useState(null)

  useEffect(() => {
    let active = true
    setScopeLoading(true); setScopeError(''); setStateLabel('Running'); onStateChange('Running')
    apiFetch(`${apiBase}/api/s6/scopes`).then(async result => {
      const body = await readBody(result)
      if (!result.ok) throw Object.assign(new Error(errorMessage(body, `Could not load permitted datasets (HTTP ${result.status}).`)), { status: result.status })
      if (!Array.isArray(body.scopes) || body.scopes.some(scope => typeof scope !== 'string')) throw new Error('The S6 scope response is invalid.')
      if (active) { setScopes(body.scopes); setSelected([]); setStateLabel(body.scopes.length ? 'Not yet run' : 'Unavailable'); onStateChange(body.scopes.length ? 'Not yet run' : 'Unavailable') }
    }).catch(err => {
      if (active) { const next = err.status === 401 || err.status === 403 || err.status === 503 ? 'Unavailable' : 'Failed'; setScopeError(err.message || 'S6 dataset scopes are unavailable.'); setStateLabel(next); onStateChange(next) }
    }).finally(() => { if (active) setScopeLoading(false) })
    return () => { active = false }
  }, [apiBase, apiFetch, onStateChange])

  function toggleScope(scope) {
    setSelected(current => current.includes(scope) ? current.filter(item => item !== scope) : [...current, scope])
  }

  async function submit(event) {
    event.preventDefault()
    if (busy || !query.trim() || !selected.length) return
    setBusy(true); setError(''); setResponse(null); setStateLabel('Running'); onStateChange('Running')
    try {
      const result = await apiFetch(`${apiBase}/api/s6/recall`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_query: query.trim(), requested_scope: selected }) })
      const body = await readBody(result)
      if (!result.ok) throw Object.assign(new Error(errorMessage(body, `S6 request failed (HTTP ${result.status}).`)), { status: result.status })
      if (!body?.s6_response || typeof body.s6_response !== 'object') throw new Error('S6 returned an invalid response.')
      setResponse(body.s6_response); setStateLabel('Successful'); onStateChange('Successful')
    } catch (err) {
      setError(err.message || 'S6 could not complete the request.')
      const next = err.status === 401 || err.status === 403 || err.status === 503 ? 'Unavailable' : 'Failed'
      setStateLabel(next); onStateChange(next)
    } finally { setBusy(false) }
  }

  const result = response
  return <section className="integrated-agent-detail" aria-label="S6 Recall and Knowledge Agent">
    <div className="integrated-agent-detail-head"><div className="integrated-agent-card-icon"><BookOpenCheck size={20}/></div><div><h2>S6 Recall and Knowledge Agent</h2><p>Search only datasets authorized for your current Care Compass session.</p></div><span className={'integrated-agent-status '+(stateLabel === 'Running' ? 'is-running' : stateLabel === 'Successful' ? 'is-success' : stateLabel === 'Failed' ? 'is-failed' : stateLabel === 'Unavailable' ? 'is-unavailable' : '')} role="status">{stateLabel}</span></div>
    <p className="integrated-agent-memory-note">Case and workflow memory is unavailable. S6 currently uses authorized operational records only.</p>
    {scopeLoading ? <p className="integrated-agent-loading" role="status">Loading datasets permitted for this session…</p> : scopeError ? <p className="integrated-agent-error" role="alert">{scopeError}</p> : scopes.length ? <form className="s6-recall-form" onSubmit={submit}>
      <fieldset className="s6-scope-list"><legend>Authorized datasets</legend>{scopes.map(scope => <label key={scope}><input type="checkbox" checked={selected.includes(scope)} onChange={() => toggleScope(scope)}/><span>{scope.replaceAll('_', ' ')}</span><code>{scope}</code></label>)}</fieldset>
      <label className="s6-query-label">Your question<textarea required rows="3" maxLength={5000} value={query} onChange={event => setQuery(event.target.value)} placeholder="Ask a question about the selected authorized records…" /></label>
      {error && <p className="integrated-agent-error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy || !query.trim() || !selected.length}><Search size={15}/>{busy ? 'Searching authorized records…' : 'Ask S6'}</button>
    </form> : <p className="integrated-agent-empty">No datasets are available for this session.</p>}
    {result && <section className="integrated-agent-result" aria-label="S6 recall response">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">RECALL RESULT</span><h3>{result.response_type || 'Operational response'}</h3></div><span className="tag teal">{result.response_status || 'unknown'}</span></div>
      <p className="integrated-agent-answer">{result.answer || 'No answer returned.'}</p>
      <div className="integrated-result-columns">
        <section><h4>Operational status</h4><p>{result.operational_status || 'Not available'}</p></section>
        <section><h4>Key facts</h4>{result.key_facts?.length ? <ul>{result.key_facts.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>No facts returned.</p>}</section>
        <section><h4>Risks</h4>{result.identified_risks?.length ? <ul>{result.identified_risks.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>No risks returned.</p>}</section>
        <section><h4>Recommendations</h4>{result.recommendations?.length ? <ul>{result.recommendations.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>No recommendations returned.</p>}</section>
      </div>
      <section><h4>Evidence sources</h4>{result.evidence_sources?.length ? <ul className="s6-evidence-list">{result.evidence_sources.map((item, index) => <li key={item.source_id || index}><b>{item.source_id || 'Source ID unavailable'}</b><span>{item.source_name || item.source_type || 'Care Compass source'} · record {item.record_id || 'Not supplied'}</span>{item.reference && <code>{item.reference}</code>}</li>)}</ul> : <p className="integrated-agent-empty">No authorized records or evidence citations were returned.</p>}</section>
      <section><h4>Limitations</h4>{result.limitations?.length ? <ul>{result.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>Case/workflow memory unavailable; no additional limitations returned.</p>}</section>
    </section>}
  </section>
}
