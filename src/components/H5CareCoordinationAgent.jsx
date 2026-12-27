import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, ClipboardCheck, RefreshCw } from 'lucide-react'

async function readRows(apiFetch, url) {
  const response = await apiFetch(url)
  const payload = await response.json().catch(() => null)
  if (!response.ok || !Array.isArray(payload?.rows)) throw new Error(payload?.detail?.error || `Care records unavailable (HTTP ${response.status}).`)
  return payload.rows
}

function apiError(payload, status) {
  const detail = payload?.detail
  return (typeof detail === 'string' ? detail : detail?.error || detail?.message) || `H5 request failed (HTTP ${status}).`
}

export default function H5CareCoordinationAgent({ apiBase, apiFetch }) {
  const [patients, setPatients] = useState([])
  const [episodes, setEpisodes] = useState([])
  const [patientId, setPatientId] = useState('')
  const [episodeId, setEpisodeId] = useState('')
  const [actions, setActions] = useState('')
  const [rationale, setRationale] = useState('')
  const [evidenceIds, setEvidenceIds] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    let active = true
    Promise.all([
      readRows(apiFetch, `${apiBase}/api/data/patients?limit=50000`),
      readRows(apiFetch, `${apiBase}/api/data/therapy_episodes?limit=50000`),
    ]).then(([patientRows, episodeRows]) => {
      if (active) { setPatients(patientRows); setEpisodes(episodeRows) }
    }).catch(e => { if (active) setError(e.message || 'Authorized care records are unavailable.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [apiBase, apiFetch])

  const patientEpisodes = useMemo(() => episodes.filter(row => row.patient_id === patientId), [episodes, patientId])
  async function coordinate(event) {
    event.preventDefault(); setBusy(true); setError(''); setResult(null)
    try {
      const response = await apiFetch(`${apiBase}/api/v1/agents/h5/coordinate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          patient_id: patientId,
          therapy_episode_id: episodeId,
          candidate_action_types: actions.split(',').map(x => x.trim()).filter(Boolean),
          rationale,
          evidence_ids: evidenceIds.split(',').map(x => x.trim()).filter(Boolean),
        }),
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok) throw new Error(apiError(payload, response.status))
      setResult(payload)
    } catch (e) { setError(e.message || 'H5 coordination is unavailable.') }
    finally { setBusy(false) }
  }

  return <section className="h5-coordination" aria-label="H5 Care Coordination Agent">
    <header className="h5-header"><span><ClipboardCheck size={15}/> H5 - CARE COORDINATION</span><h2>Coordinate an existing care action</h2>
      <p>H5 checks H4 eligibility and existing interventions. It cannot approve or create tasks without the authorized C5 gateway.</p></header>
    <p className="h5-guard"><AlertTriangle size={15}/> No policy or approval is inferred. H4 must permit an exact action; H5 does not create or activate tasks.</p>
    <form className="h5-form" onSubmit={coordinate}>
      <label>Patient<select required value={patientId} disabled={loading} onChange={e => { setPatientId(e.target.value); setEpisodeId(''); setResult(null) }}>
        <option value="">Select patient</option>{patients.map(p => <option key={p.patient_id} value={p.patient_id}>{[p.first_name,p.last_name].filter(Boolean).join(' ') || p.patient_id} - {p.patient_id}</option>)}
      </select></label>
      <label>Therapy episode<select required value={episodeId} disabled={!patientId || loading} onChange={e => { setEpisodeId(e.target.value); setResult(null) }}>
        <option value="">Select episode</option>{patientEpisodes.map(e => <option key={e.therapy_episode_id} value={e.therapy_episode_id}>{e.therapy_episode_id} - {e.care_plan_tier || 'tier unavailable'}</option>)}
      </select></label>
      <label>Candidate action types (comma separated)<input required value={actions} onChange={e => setActions(e.target.value)} placeholder="Action names checked exactly by H4"/></label>
      <label>Coordination rationale<textarea required maxLength={2000} value={rationale} onChange={e => setRationale(e.target.value)} rows={3}/></label>
      <label>Evidence reference IDs (comma separated, optional)<input value={evidenceIds} onChange={e => setEvidenceIds(e.target.value)}/></label>
      <small>Submitted evidence IDs are carried as unverified references; H5 does not authenticate evidence by ID alone.</small>
      <button className="secondary" type="submit" disabled={loading || busy}>{busy ? 'Checking H4 and interventions...' : <><RefreshCw size={14}/> Check coordination</>}</button>
    </form>
    {loading && <p className="h5-muted" role="status">Loading authorized patient and episode records...</p>}
    {error && <p className="h5-error" role="alert">{error}</p>}
    {result && <section className={`h5-result ${result.status}`} aria-label="H5 coordination result">
      <h3>Coordination status: {result.status.replaceAll('_', ' ')}</h3>
      <p>{result.next_step}</p>
      {result.recommended_action_type && <p><b>Candidate:</b> {result.recommended_action_type}</p>}
      {result.existing_intervention_id && <p><b>Existing intervention:</b> {result.existing_intervention_id}. No duplicate was created.</p>}
      <p><b>Task created:</b> {result.task_created ? 'Yes' : 'No'}</p>
      <p><b>Approval status:</b> {result.approval_status}</p>
      <p><b>Evidence references:</b> {result.evidence_ids?.length ? `${result.evidence_ids.join(', ')} (${result.evidence_status})` : 'None supplied'}</p>
      <div className="h5-context"><b>Context availability</b>{Object.entries(result.context_status || {}).filter(([key]) => !key.endsWith('_message')).map(([key,value]) => <span key={key}>{key.replaceAll('_',' ')}: {String(value)}</span>)}</div>
      <div className="h5-eligibility"><b>H4 eligibility: {result.eligibility?.decision?.replaceAll('_',' ') || 'unavailable'}</b>
        <span>Policy: {result.eligibility?.policy_reference || 'none'} - {result.eligibility?.policy_version || 'no version'}</span>
        {!!result.eligibility?.reason_codes?.length && <span>Reasons: {result.eligibility.reason_codes.join(', ')}</span>}
      </div>
      {result.status === 'authorization_pending' && <p className="h5-gateway">C5 approval/task-creation gateway unavailable. This is a proposal only.</p>}
    </section>}
  </section>
}
