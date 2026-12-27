import { useEffect, useMemo, useState } from 'react'
import { Activity, Check, RefreshCw, ShieldAlert, X } from 'lucide-react'

async function readAgentResponse(response) {
  const contentType = response.headers.get('content-type') || ''
  if (!contentType.includes('application/json')) {
    await response.text()
    throw new Error(`H6 service returned a non-JSON response (HTTP ${response.status}).`)
  }
  try { return await response.json() }
  catch { throw new Error(`H6 service returned invalid JSON (HTTP ${response.status}).`) }
}

function responseError(payload, fallback) {
  const detail = payload?.detail
  return (typeof detail === 'string' ? detail : detail?.error || detail?.message) || payload?.error || fallback
}

export default function H6NurseAgent({ apiBase, apiFetch, patients, nurses, onRefresh, approverName }) {
  const [patientId, setPatientId] = useState('')
  const [specialty, setSpecialty] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [rejectReason, setRejectReason] = useState('')
  const specialties = useMemo(() => [...new Set(nurses.map(n => n.specialty).filter(Boolean))].sort(), [nurses])
  const selectedPatient = patients.find(p => p.id === patientId)

  useEffect(() => {
    if (!specialty && specialties.length) setSpecialty(specialties[0])
  }, [specialties, specialty])

  async function loadRecommendations() {
    if (!patientId || !specialty) return
    setBusy(true); setError(''); setMessage('')
    try {
      const query = new URLSearchParams({ patient_id: patientId, specialty })
      const response = await apiFetch(`${apiBase}/api/h6/recommendations?${query}`)
      const payload = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(payload, 'Could not generate H6 recommendations'))
      setResult(payload)
    } catch (e) { setError(e.message || 'Could not generate H6 recommendations') }
    finally { setBusy(false) }
  }

  useEffect(() => { setResult(null); if (patientId && specialty) loadRecommendations() }, [patientId, specialty])

  async function decide(candidate, decision) {
    setBusy(true); setError(''); setMessage('')
    try {
      const response = await apiFetch(`${apiBase}/api/h6/recommendations/${encodeURIComponent(patientId)}/${decision}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(decision === 'approve'
          ? { nurse_id: candidate.nurse_id, specialty }
          : { nurse_id: candidate.nurse_id, specialty, reason: rejectReason }),
      })
      const payload = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(payload, `Could not ${decision} recommendation`))
      setMessage(decision === 'approve' ? 'Assignment approved and saved. The dashboard is refreshing.' : 'Recommendation rejected and recorded in the audit trail.')
      await onRefresh()
      await loadRecommendations()
    } catch (e) { setError(e.message || `Could not ${decision} recommendation`) }
    finally { setBusy(false) }
  }

  return <section className="panel h6-agent-panel">
    <div className="panel-head"><div><h2><Activity/> H6 AI Nurse Assignment Agent</h2><p>Explainable nurse recommendations from live patient, nurse, and active assignment records. {approverName || 'The authenticated Head Nurse'} must approve every assignment change.</p></div><span className="tag teal">HUMAN APPROVAL REQUIRED</span></div>
    <div className="h6-controls">
      <label>Patient<select value={patientId} onChange={e => setPatientId(e.target.value)}><option value="">Select a patient</option>{patients.filter(p => !/discharged|closed|inactive/i.test(p.status || '')).map(p => <option key={p.id} value={p.id}>{p.name} · {p.id} · {p.risk}</option>)}</select></label>
      <label>Care specialty<select value={specialty} onChange={e => setSpecialty(e.target.value)}>{specialties.map(value => <option key={value}>{value}</option>)}</select></label>
      <button className="secondary" disabled={!patientId || busy} onClick={loadRecommendations}><RefreshCw size={14}/> Refresh ranking</button>
    </div>
    {selectedPatient && <div className="h6-patient-context"><b>{selectedPatient.name}</b><span>{selectedPatient.id}</span><span>Care: {selectedPatient.care}</span><span>Condition: {selectedPatient.source?.primary_condition || selectedPatient.detail || 'Not recorded'}</span><span>Risk: {selectedPatient.risk}</span><span>Current nurse: {selectedPatient.nurse}</span></div>}
    {error && <p className="h6-error" role="alert">{error}</p>}{message && <p className="h6-success" role="status">{message}</p>}
    {busy && !result && <p className="empty">Calculating recommendations from live data…</p>}
    {result && <>
      {!result.ranked_candidates.length && <p className="empty">No eligible nurse matched the selected specialty, active availability, hospital and recorded capacity. Review excluded candidates below.</p>}
      <div className="h6-candidates">{result.ranked_candidates.map((candidate, index) => <article className="h6-candidate" key={candidate.nurse_id}>
        <div className="h6-rank">{index + 1}</div><div className="h6-candidate-main"><b>{candidate.nurse_name}</b><small>{candidate.nurse_id} · {candidate.specialty} · {candidate.shift || 'Shift not recorded'}</small><div className="h6-reasons">{candidate.reasons.map(reason => <span key={reason}>{reason}</span>)}</div>{candidate.patient_context_flags.map(flag => <small className="h6-flag" key={flag}><ShieldAlert size={13}/>{flag}</small>)}</div>
        <div className="h6-score"><b>{candidate.score.toFixed(1)}</b><small>H6 score</small><small>{candidate.current_load}/{candidate.capacity} assigned</small></div>
        <div className="h6-actions"><button className="h6-approve" disabled={busy || candidate.is_current_assignment} onClick={() => decide(candidate, 'approve')}><Check size={14}/>{candidate.is_current_assignment ? 'Currently assigned' : `${approverName || 'Head Nurse'}: approve`}</button><button className="h6-reject" disabled={busy} onClick={() => decide(candidate, 'reject')}><X size={14}/>{approverName || 'Head Nurse'}: reject</button></div>
      </article>)}</div>
      {result.excluded_candidates.length > 0 && <details className="h6-excluded"><summary>{result.excluded_candidates.length} excluded nurses</summary>{result.excluded_candidates.slice(0, 20).map(item => <span key={item.nurse_id}>{item.nurse_name} · {item.reason}</span>)}</details>}
      <div className="h6-limitations"><b>Decision support limitations</b><ul>{result.limitations.map(item => <li key={item}>{item}</li>)}</ul></div>
    </>}
    {!patientId && <p className="empty">Choose a patient and care specialty to generate a read-only ranking.</p>}
    <input className="h6-reject-reason" value={rejectReason} onChange={e => setRejectReason(e.target.value)} maxLength={1000} placeholder="Optional reason for rejecting a recommendation" aria-label="Reason for rejecting a recommendation"/>
  </section>
}
