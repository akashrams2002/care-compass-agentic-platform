import { useState } from 'react'
import { Route, Send } from 'lucide-react'

async function readBody(response) { try { return await response.json() } catch { return {} } }
function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail)
  return body?.error || body?.message || fallback
}

export default function C1Router({ apiBase, apiFetch, onStateChange = () => {}, onRoutingResult = () => {} }) {
  const [userInput, setUserInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (busy || !userInput.trim()) return
    setBusy(true); setError(''); setResult(null); onRoutingResult(null); onStateChange('Running')
    try {
      const response = await apiFetch(`${apiBase}/api/c1/route`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_input: userInput.trim() }),
      })
      const body = await readBody(response)
      if (!response.ok) throw new Error(errorMessage(body, `C1 request failed (HTTP ${response.status}).`))
      if (!body?.routing_decision || typeof body.routing_decision !== 'object') throw new Error('C1 returned an invalid routing response.')
      setResult(body)
      onRoutingResult(body)
      onStateChange(body.route_outcome === 'READY_FOR_C2' ? 'Successful' : body.route_outcome || 'Complete')
    } catch (err) {
      setError(err.message || 'C1 could not route this request.')
      onStateChange(err instanceof TypeError ? 'Unavailable' : 'Failed')
    } finally { setBusy(false) }
  }

  const decision = result?.routing_decision
  const groups = decision?.agent_chain?.execution_groups || []
  const services = decision?.conditional_shared_services || {}
  return <section className="integrated-agent-detail" aria-label="C1 Router">
    <div className="integrated-agent-detail-head">
      <div className="integrated-agent-card-icon"><Route size={20}/></div>
      <div><h2>C1 Router</h2><p>Classify a request and prepare a validated workflow handoff for C2. C1 does not execute agents.</p></div>
      <span className={'integrated-agent-status '+(busy ? 'is-running' : result?.route_outcome === 'READY_FOR_C2' ? 'is-success' : error ? 'is-failed' : '')} role="status">{busy ? 'Running' : result?.route_outcome || (error ? 'Failed' : 'Not yet run')}</span>
    </div>
    <form className="s6-recall-form" onSubmit={submit}>
      <label className="s6-query-label">Care Compass request<textarea required rows="4" maxLength={10000} value={userInput} onChange={event => setUserInput(event.target.value)} placeholder="Describe the care or device request to route…" /></label>
      {error && <p className="integrated-agent-error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy || !userInput.trim()}><Send size={15}/>{busy ? 'Routing…' : 'Route with C1'}</button>
    </form>
    {decision && <section className="integrated-agent-result" aria-label="C1 routing result">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">ROUTING DECISION</span><h3>{decision.workflow?.workflow_name || 'No workflow selected'}</h3></div><span className="tag teal">{result.route_outcome}</span></div>
      {result.clarification_message && <p className="integrated-agent-answer">{result.clarification_message}</p>}
      {result.fallback_message && <p className="integrated-agent-answer">{result.fallback_message}</p>}
      <div className="integrated-result-columns">
        <section><h4>Request and decision</h4><p>Request ID: <code>{result.request_id}</code></p><p>Decision ID: <code>{decision.decision_id || 'Not supplied'}</code></p><p>Intent: {decision.classification?.intent || 'Not classified'}</p><p>Domain: {decision.classification?.domain || 'Not classified'}</p><p>Confidence: {decision.classification?.confidence ?? 'Not supplied'}</p></section>
        <section><h4>C2 handoff</h4><p>Status: {decision.status || 'Not supplied'}</p><p>Validation: {decision.validation?.validation_status || 'Not supplied'}</p><p>Target: {decision.handoff?.target || 'Not supplied'}</p><p>Ready: {decision.handoff?.ready === true ? 'Yes' : 'No'}</p><p>Execution started: {decision.execution_started === true ? 'Yes' : 'No'}</p><p>Execution permission: {decision.handoff?.execution_permission === true ? 'Yes' : 'No'}</p></section>
      </div>
      <section><h4>Selected agent groups</h4>{groups.length ? groups.map(group => <div className="c1-route-group" key={group.group_id}><b>{group.group_id} · {group.mode}</b><ul>{(group.agents || []).map(agent => <li key={`${agent.demo}/${agent.agent_id}`}>{agent.demo}/{agent.agent_id} — {agent.component}</li>)}</ul></div>) : <p>No agent groups were selected.</p>}</section>
      {Object.keys(services).length > 0 && <section><h4>Conditional shared services</h4><ul>{Object.entries(services).map(([id, service]) => <li key={id}><b>{id}</b> — {service.component}. Conditions: {(service.invoke_when || []).join('; ') || 'Not supplied'}</li>)}</ul></section>}
      {decision.validation?.validation_errors?.length > 0 && <section><h4>Validation details</h4><ul>{decision.validation.validation_errors.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
    </section>}
  </section>
}
