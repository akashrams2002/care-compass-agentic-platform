import { useState } from 'react'
import { FileSearch, Send } from 'lucide-react'

const decisionTypes = ['flag', 'risk_assessment', 'alert', 'decision', 'recommendation', 'sla_status', 'other']
const noop = () => {}

function makeId(prefix) {
  return `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`}`
}

async function readBody(response) {
  try { return await response.json() } catch { return {} }
}

function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail.fields || detail)
  return body?.error || body?.message || fallback
}

function pretty(value) { return JSON.stringify(value, null, 2) }

export default function S5Explanation({ apiBase, apiFetch, onStateChange = noop }) {
  const [ids, setIds] = useState(() => ({ request_id: makeId('REQ'), explanation_id: makeId('EXP'), decision_id: makeId('DEC') }))
  const [domain, setDomain] = useState('CARE')
  const [agentId, setAgentId] = useState('')
  const [agentName, setAgentName] = useState('')
  const [decisionType, setDecisionType] = useState('decision')
  const [decisionLabel, setDecisionLabel] = useState('')
  const [decisionValue, setDecisionValue] = useState('')
  const [factorsText, setFactorsText] = useState('[]')
  const [evidenceText, setEvidenceText] = useState('[]')
  const [confidenceText, setConfidenceText] = useState('')
  const [warningsText, setWarningsText] = useState('')
  const [metadataText, setMetadataText] = useState('{}')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (busy) return
    setBusy(true); setError(''); setResult(null); onStateChange('Running')
    try {
      const contributing_factors = JSON.parse(factorsText)
      const evidence = JSON.parse(evidenceText)
      const additional_metadata = JSON.parse(metadataText)
      const confidence = confidenceText.trim() ? JSON.parse(confidenceText) : null
      const warnings = warningsText.split('\n').map(item => item.trim()).filter(Boolean)
      if (!Array.isArray(contributing_factors) || !Array.isArray(evidence) || !additional_metadata || Array.isArray(additional_metadata) || typeof additional_metadata !== 'object') {
        throw new Error('Factors and evidence must be JSON arrays, and provenance metadata must be a JSON object.')
      }
      const body = {
        request_id: ids.request_id,
        explanation_id: ids.explanation_id,
        domain,
        source_agent: { agent_id: agentId.trim(), agent_name: agentName.trim() },
        decision: { decision_id: ids.decision_id, decision_type: decisionType, decision_label: decisionLabel.trim(), decision_value: decisionValue },
        contributing_factors,
        evidence,
        confidence,
        warnings,
        user_context: {},
        caller: { component_id: 'care_compass_frontend', request_purpose: 'Explain the supplied source-backed decision', authorization_context: {} },
        additional_metadata,
      }
      const response = await apiFetch(`${apiBase}/api/s5/explanations`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      const payload = await readBody(response)
      if (!response.ok) throw new Error(errorMessage(payload, `S5 request failed (HTTP ${response.status}).`))
      if (!payload?.explanation) throw new Error('S5 returned an invalid explanation response.')
      setResult(payload); onStateChange('Successful')
    } catch (err) {
      const message = err instanceof SyntaxError ? 'Check the JSON in factors, evidence, confidence or provenance metadata.' : err.message || 'S5 could not complete the request.'
      setError(message); onStateChange(err instanceof TypeError ? 'Unavailable' : 'Failed')
    } finally { setBusy(false) }
  }

  const explanation = result?.explanation
  const request = result?.source_request
  return <section className="integrated-agent-detail" aria-label="S5 Explanation Agent">
    <div className="integrated-agent-detail-head"><div className="integrated-agent-card-icon"><FileSearch size={20}/></div><div><h2>S5 Explanation Agent</h2><p>Submit a complete, source-backed ExplanationRequest. The authenticated backend supplies the user role.</p></div><span className={'integrated-agent-status '+(busy ? 'is-running' : error ? 'is-failed' : result ? 'is-success' : '')} role="status">{busy ? 'Running' : error ? 'Failed' : result ? 'Successful' : 'Not yet run'}</span></div>
    <div className="integrated-agent-notice" role="note">Enter only decision facts and evidence supplied by a trusted source. Evidence references are structurally checked by S5; semantic support is not verified.</div>
    <form className="s5-explanation-form" onSubmit={submit}>
      <div className="integrated-form-grid">
        <label>Domain<select value={domain} onChange={event => setDomain(event.target.value)}><option value="CARE">CARE</option><option value="DEVICE">DEVICE</option></select></label>
        <label>Source agent ID<input required value={agentId} onChange={event => setAgentId(event.target.value)} /></label>
        <label>Source agent name<input required value={agentName} onChange={event => setAgentName(event.target.value)} /></label>
        <label>Decision type<select value={decisionType} onChange={event => setDecisionType(event.target.value)}>{decisionTypes.map(type => <option key={type} value={type}>{type}</option>)}</select></label>
        <label>Decision label<input required value={decisionLabel} onChange={event => setDecisionLabel(event.target.value)} /></label>
        <label>Decision value<input required value={decisionValue} onChange={event => setDecisionValue(event.target.value)} /></label>
      </div>
      <details className="integrated-advanced-fields" open>
        <summary>Source details and provenance</summary>
        <div className="integrated-form-grid">
          <label>Contributing factors (JSON array)<textarea rows="4" value={factorsText} onChange={event => setFactorsText(event.target.value)} /></label>
          <label>Evidence records and references (JSON array)<textarea rows="4" value={evidenceText} onChange={event => setEvidenceText(event.target.value)} /></label>
          <label>Upstream confidence (JSON object, optional)<textarea rows="3" value={confidenceText} onChange={event => setConfidenceText(event.target.value)} placeholder='e.g. {"score": 0.8, "level": "HIGH"}' /></label>
          <label>Warnings (one per line)<textarea rows="3" value={warningsText} onChange={event => setWarningsText(event.target.value)} /></label>
          <label className="integrated-wide-field">Additional source provenance metadata (JSON object)<textarea rows="3" value={metadataText} onChange={event => setMetadataText(event.target.value)} /></label>
        </div>
      </details>
      {error && <p className="integrated-agent-error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy || !agentId.trim() || !agentName.trim() || !decisionLabel.trim() || !decisionValue.trim()}><Send size={15}/>{busy ? 'Submitting explanation…' : 'Submit to S5'}</button>
    </form>
    {explanation && <section className="integrated-agent-result" aria-label="S5 explanation result">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">EXPLANATION RESULT</span><h3>{explanation.decision_explanation?.title || explanation.explanation_status}</h3></div><span className="tag teal">{explanation.explanation_status}</span></div>
      <p className="integrated-agent-answer">{explanation.decision_explanation?.summary || 'No explanation summary was returned.'}</p>
      <div className="integrated-result-columns">
        <section><h4>Confidence and decision</h4><p>Score: {request?.confidence?.score ?? explanation.metadata?.confidence_score ?? 'Not supplied'}</p><p>Level: {request?.confidence?.level || 'Not supplied'}</p><p>{request?.confidence?.explanation || 'No confidence explanation supplied.'}</p></section>
        <section><h4>Validation</h4><p>Evidence references: {explanation.validation?.evidence_reference_status || 'Unavailable'}</p><p>Factor mapping: {explanation.validation?.factor_mapping_status || 'Unavailable'}</p><p>Semantic support verified: {explanation.metadata?.semantic_support_verified === true ? 'Yes' : 'No'}</p></section>
      </div>
      <section><h4>Contributing factors</h4>{explanation.decision_explanation?.contributing_factors?.length ? <ul>{explanation.decision_explanation.contributing_factors.map(item => <li key={item.factor_id}><b>{item.factor_id}</b> — {item.explanation} {item.evidence_ids?.length ? <small>Evidence IDs: {item.evidence_ids.join(', ')}</small> : null}</li>)}</ul> : <p>No factors returned.</p>}</section>
      <section><h4>Evidence references and provenance</h4>{explanation.evidence_references?.length ? <ul>{explanation.evidence_references.map(item => <li key={item.evidence_id}><b>{item.evidence_id}</b> · source {item.source_id || 'not supplied'}</li>)}</ul> : <p>No evidence references returned.</p>}{request?.evidence?.length ? <details><summary>Returned source provenance</summary><pre>{pretty(request.evidence.map(item => ({ evidence_id: item.evidence_id, source_id: item.source_id, source_type: item.source_type, metadata: item.metadata })))}</pre></details> : <p>No source evidence was submitted.</p>}</section>
      <section><h4>Warnings and limitations</h4>{[...(request?.warnings || []), ...(explanation.limitations || []), ...(explanation.validation?.unsupported_claims || [])].length ? <ul>{[...(request?.warnings || []), ...(explanation.limitations || []), ...(explanation.validation?.unsupported_claims || [])].map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul> : <p>No warnings or limitations returned.</p>}</section>
    </section>}
  </section>
}
