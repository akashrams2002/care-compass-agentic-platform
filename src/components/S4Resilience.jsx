import { useState } from 'react'
import { ShieldCheck } from 'lucide-react'

async function readBody(response) { try { return await response.json() } catch { return {} } }
function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail)
  return body?.error || body?.message || fallback
}

function EntityList({ title, items = [] }) {
  return <section><h4>{title} ({items.length})</h4>{items.length ? <ul>{items.map((item, index) => <li key={`${item.entity_type}-${item.entity_id}-${index}`}><b>{item.entity_id}</b> · {item.impact_description || item.entity_type}{item.dependency_reference ? ` · ${item.dependency_reference}` : ''}{item.source_system && ` · ${item.source_system}:${item.source_id || item.entity_id}`}</li>)}</ul> : <p>No matching records returned.</p>}</section>
}

export default function S4Resilience({ apiBase, apiFetch, onStateChange = () => {} }) {
  const [alertId, setAlertId] = useState('')
  const [requestId, setRequestId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (busy || !alertId.trim()) return
    const body = { alert_id: alertId.trim() }
    if (requestId.trim()) body.request_id = requestId.trim()
    setBusy(true); setError(''); setResult(null); onStateChange('Running')
    try {
      const response = await apiFetch(`${apiBase}/api/s4/assess`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      const payload = await readBody(response)
      if (!response.ok) throw new Error(errorMessage(payload, `S4 request failed (HTTP ${response.status}).`))
      setResult(payload)
      onStateChange(payload.response?.processing_status || 'Complete')
    } catch (err) {
      setError(err.message || 'S4 could not assess this disruption.')
      onStateChange(err instanceof TypeError ? 'Unavailable' : 'Failed')
    } finally { setBusy(false) }
  }

  const response = result?.response
  const impact = response?.impact_assessment
  const recovery = response?.recovery_record
  const evidence = response?.evidence || []
  return <section className="integrated-agent-detail" aria-label="S4 Component Resilience Agent">
    <div className="integrated-agent-detail-head">
      <div className="integrated-agent-card-icon"><ShieldCheck size={20}/></div>
      <div><h2>S4 Component Resilience Agent</h2><p>Assess an existing Care Compass resilience alert through the seven-stage deterministic workflow.</p></div>
      <span className={'integrated-agent-status '+(busy ? 'is-running' : response?.processing_status === 'SUCCESS' ? 'is-success' : response?.processing_status === 'PARTIAL_SUCCESS' || error ? 'is-failed' : '')} role="status">{busy ? 'Running' : response?.processing_status || (error ? 'Failed' : 'Not yet run')}</span>
    </div>
    <form className="s6-recall-form" onSubmit={submit}>
      <label className="s6-query-label">Existing resilience alert ID<input required maxLength={64} value={alertId} onChange={event => setAlertId(event.target.value)} placeholder="Care Compass alert ID"/></label>
      <label className="s6-query-label">Request ID (optional)<input maxLength={100} value={requestId} onChange={event => setRequestId(event.target.value)} placeholder="Correlation ID"/></label>
      <p>Disruption, dependency and evidence data are loaded from Care Compass records. No recovery progress is inferred when no recovery record exists.</p>
      {error && <p className="integrated-agent-error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy || !alertId.trim()}>{busy ? 'Assessing disruption…' : 'Run S4 resilience assessment'}</button>
    </form>
    {response && <section className="integrated-agent-result" aria-label="S4 resilience result">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">COMPONENT RESILIENCE</span><h3>{response.disruption?.event_type || 'Disruption'} · {response.disruption?.disruption_id}</h3></div><span className="tag teal">{response.processing_status}</span></div>
      <p>Source: {result.source_record?.source_system} · {result.source_record?.table}/{result.source_record?.record_id}</p>
      <p>Data classification: <b>{result.source_data_classification}</b>{response.disruption?.additional_data?.synthetic_record && ' · Synthetic/demo record'}</p>
      {(response.disruption?.additional_data?.severity || response.disruption?.additional_data?.alert_status) && <p>Recorded alert status: {response.disruption.additional_data.severity || 'Severity not supplied'} · {response.disruption.additional_data.alert_status || 'Status not supplied'}</p>}
      <p>{response.disruption?.description}</p>
      <section><h4>Workflow stages</h4><ol>{(result.workflow_stages || []).map(stage => <li key={stage}>{stage}</li>)}</ol></section>
      <div className="integrated-result-columns">
        <EntityList title="Affected hospitals" items={impact?.impacted_hospitals}/>
        <EntityList title="Affected shipments" items={impact?.impacted_shipments}/>
      </div>
      <EntityList title="Patient dependencies (not confirmed harm)" items={impact?.impacted_patients}/>
      {impact?.impact_summary && <p><b>Impact assessment:</b> {impact.impact_summary}</p>}
      <section><h4>Recovery tracking</h4><p>Response status: {recovery?.response_status || 'Not recorded'}</p><p>Recovery status: {recovery?.recovery_status || 'Not recorded'}</p><p>Recorded updates: {recovery?.updates?.length || 0}</p></section>
      <section><h4>Evidence records ({evidence.length})</h4>{evidence.length ? <ul>{evidence.map(item => <li key={item.evidence_id}><b>{item.evidence_type}</b> · {item.reference || item.source_id || 'Reference not supplied'}{item.entity_id && ` · entity ${item.entity_id}`}{item.source_system && ` · ${item.source_system}`}{item.metadata?.synthetic_record && ' · synthetic/demo source'}</li>)}</ul> : <p>No evidence records returned.</p>}</section>
      {(response.warnings || []).length > 0 && <section><h4>Warnings</h4><ul>{response.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></section>}
    </section>}
  </section>
}
