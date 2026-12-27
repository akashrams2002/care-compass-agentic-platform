import { useState } from 'react'
import { Workflow } from 'lucide-react'

async function readBody(response) { try { return await response.json() } catch { return {} } }
function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail)
  return body?.error || body?.message || fallback
}

export default function C2Supervisor({ apiBase, apiFetch, c1Result, onStateChange = () => {} }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const decision = c1Result?.routing_decision
  const ready = c1Result?.route_outcome === 'READY_FOR_C2' && decision?.routing_ready === true && decision?.handoff?.ready === true && typeof c1Result?.handoff_token === 'string' && c1Result.handoff_token.length > 20

  async function execute() {
    if (busy || !ready) return
    setBusy(true); setError(''); setResult(null); onStateChange('Running')
    try {
      const response = await apiFetch(`${apiBase}/api/c2/execute`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ routing_decision: decision, handoff_token: c1Result.handoff_token }),
      })
      const body = await readBody(response)
      if (!response.ok) throw new Error(errorMessage(body, `C2 request failed (HTTP ${response.status}).`))
      setResult(body)
      onStateChange(body.execution_status === 'SUCCESS' ? 'Successful' : body.execution_status || 'Complete')
    } catch (err) {
      setError(err.message || 'C2 could not execute this handoff.')
      onStateChange(err instanceof TypeError ? 'Unavailable' : 'Failed')
    } finally { setBusy(false) }
  }
  const groups = result?.aggregated_result?.group_results || []
  const agents = result?.aggregated_result?.agent_results || []
  const selectedGroups = decision?.agent_chain?.execution_groups || []
  return <section className="integrated-agent-detail" aria-label="C2 Supervisor">
    <div className="integrated-agent-detail-head">
      <div className="integrated-agent-card-icon"><Workflow size={20}/></div>
      <div><h2>C2 Supervisor</h2><p>Execute the validated handoff returned by C1 through C2's configured execution groups.</p></div>
      <span className={'integrated-agent-status '+(busy ? 'is-running' : result?.execution_status === 'SUCCESS' ? 'is-success' : error ? 'is-failed' : '')} role="status">{busy ? 'Running' : result?.execution_status || (error ? 'Failed' : 'Not yet run')}</span>
    </div>
    <section className="integrated-agent-result" aria-label="C1 routing status"><h3>C1 routing status: {c1Result?.route_outcome || 'No handoff'}</h3><p>{ready ? `Ready handoff ${decision.decision_id} for workflow ${decision.workflow?.workflow_id}.` : 'Run C1 and provide a validated READY_FOR_C2 handoff before execution.'}</p></section>
    {selectedGroups.length > 0 && <section className="integrated-agent-result" aria-label="Selected C2 execution groups"><h3>Selected agent groups</h3>{selectedGroups.map((group, index) => { const outcome = groups.find(item => item.group_id === group.group_id); return <p key={group.group_id}><b>{group.group_id}</b> · {group.mode} · {outcome?.status || (busy ? 'Running' : 'Pending')} · {(group.agents || []).map(agent => `${agent.demo}/${agent.agent_id}`).join(', ')}</p> })}</section>}
    {error && <p className="integrated-agent-error" role="alert">{error}</p>}
    <button className="primary" type="button" onClick={execute} disabled={busy || !ready}>{busy ? 'Executing C2…' : 'Execute C2 supervisor'}</button>
    {result && <section className="integrated-agent-result" aria-label="C2 supervisor result">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">SUPERVISOR EXECUTION</span><h3>{result.workflow_id || decision.workflow?.workflow_id}</h3></div><span className="tag teal">{result.c2_status}</span></div>
      <p>Authorization: {result.execution_authorized ? 'Granted by C2' : 'Blocked'} — {result.authorization_reason}</p>
      <p>Execution status: {result.execution_status}; {result.total_groups} groups; {result.total_agents} agents.</p>
      {result.mock_execution && <p className="integrated-agent-error" role="status"><strong>MOCK EXECUTION:</strong> these results are simulated and are not live agent outputs.</p>}
      {groups.map((group, index) => <section className="c1-route-group" key={group.group_id || index}><b>{group.group_id} · {group.mode || group.execution_mode} · {group.status}</b>{group.error && <p role="alert">{group.error}</p>}<ul>{(group.agent_results || []).map((agent, agentIndex) => <li key={agent.execution_id || agentIndex}><b>{agent.demo}/{agent.agent_id}</b>: {agent.status}{agent.mock_execution && ' (mock)'}{agent.error && ` — ${agent.error}`}{agent.retryable && ' · retryable'}{agent.attempt_history?.length > 0 && <ul aria-label={`${agent.agent_id} retry history`}>{agent.attempt_history.map((attempt, attemptIndex) => <li key={attemptIndex}>Attempt {attempt.attempt}: {attempt.status}{attempt.error ? ` — ${attempt.error}` : ''}</li>)}</ul>}</li>)}</ul></section>)}
      {agents.length === 0 && result.execution_authorized && <p>No agent results were returned.</p>}
      {result.errors?.length > 0 && <ul>{result.errors.map((item, index) => <li role="alert" key={index}>{item}</li>)}</ul>}
    </section>}
  </section>
}
