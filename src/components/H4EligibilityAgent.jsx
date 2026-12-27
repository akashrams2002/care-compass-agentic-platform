import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldCheck } from 'lucide-react'

function messageFor(payload, fallback) {
  const detail = payload?.detail
  return typeof detail === 'string' ? detail : detail?.error || detail?.message || payload?.message || fallback
}

async function rowsFrom(apiFetch, url) {
  const response = await apiFetch(url)
  const payload = await response.json().catch(() => null)
  if (!response.ok || !Array.isArray(payload?.rows)) throw new Error(messageFor(payload, `Care context unavailable (HTTP ${response.status}).`))
  return payload.rows
}

export default function H4EligibilityAgent({ apiBase, apiFetch }) {
  const [patients, setPatients] = useState([])
  const [episodes, setEpisodes] = useState([])
  const [patientId, setPatientId] = useState('')
  const [episodeId, setEpisodeId] = useState('')
  const [actions, setActions] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    let active = true
    Promise.all([
      rowsFrom(apiFetch, `${apiBase}/api/data/patients?limit=50000`),
      rowsFrom(apiFetch, `${apiBase}/api/data/therapy_episodes?limit=50000`),
    ]).then(([patientRows, episodeRows]) => {
      if (active) { setPatients(patientRows); setEpisodes(episodeRows) }
    }).catch(e => { if (active) setError(e.message || 'Care context could not be loaded.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [apiBase, apiFetch])

  const patientEpisodes = useMemo(() => episodes.filter(item => item.patient_id === patientId), [episodes, patientId])
  async function check(event) {
    event.preventDefault(); setBusy(true); setError(''); setResult(null)
    try {
      const response = await apiFetch(`${apiBase}/api/v1/agents/h4/eligibility-check`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          patient_id: patientId || null,
          therapy_episode_id: episodeId || null,
          action_types: actions.split(',').map(value => value.trim()).filter(Boolean),
        }),
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok) throw new Error(messageFor(payload, `H4 request failed (HTTP ${response.status}).`))
      setResult(payload)
    } catch (e) { setError(e.message || 'Eligibility evaluation is unavailable.') }
    finally { setBusy(false) }
  }

  return <section className="h4-eligibility" aria-label="H4 Eligibility and Policy Agent">
    <div className="h4-heading"><span><ShieldCheck size={15}/> H4 · DETERMINISTIC POLICY CHECK</span>
      <h2>Eligibility and policy</h2>
      <p>H4 applies an exact active approved rule. It does not create policy or make a clinical decision.</p>
    </div>
    <p className="h4-policy-empty"><AlertTriangle size={15}/> Only an exact active approved rule can mark an action permitted. Missing, ambiguous or unavailable rules return <b>needs_review</b>.</p>
    <form className="h4-form" onSubmit={check}>
      <label>Patient
        <select value={patientId} onChange={e => { setPatientId(e.target.value); setEpisodeId(''); setResult(null) }} disabled={loading}>
          <option value="">Select patient or leave blank</option>
          {patients.map(patient => <option key={patient.patient_id} value={patient.patient_id}>{[patient.first_name, patient.last_name].filter(Boolean).join(' ') || patient.patient_id} · {patient.patient_id}</option>)}
        </select>
      </label>
      <label>Therapy episode
        <select value={episodeId} onChange={e => { setEpisodeId(e.target.value); setResult(null) }} disabled={loading || !patientId}>
          <option value="">Select episode or leave blank</option>
          {patientEpisodes.map(episode => <option key={episode.therapy_episode_id} value={episode.therapy_episode_id}>{episode.therapy_episode_id} · {episode.care_plan_tier || 'tier unavailable'}</option>)}
        </select>
      </label>
      <label>Proposed action types (comma separated)
        <input value={actions} onChange={e => setActions(e.target.value)} maxLength={3000} placeholder="e.g. schedule_follow_up" aria-label="Proposed action types"/>
      </label>
      <small>Patient encounter and episode tier are resolved from authorized PostgreSQL records. Supplied threshold context cannot override stored facts.</small>
      <button className="secondary" type="submit" disabled={busy || loading}>{busy ? 'Evaluating…' : <><RefreshCw size={14}/> Check eligibility</>}</button>
    </form>
    {loading && <p className="h4-muted" role="status">Loading authorized patient and episode context…</p>}
    {error && <p className="h4-error" role="alert">{error}</p>}
    {result && <section className={`h4-result ${result.decision}`} aria-label="Eligibility result">
      <h3>{result.decision === 'permitted' ? <CheckCircle2 size={16}/> : <AlertTriangle size={16}/>} Decision: {result.decision.replaceAll('_', ' ')}</h3>
      <p>{result.decision === 'needs_review' ? 'No eligibility approval was made. Human review is required.' : 'Deterministic result from the active policy rule; review the reason codes and policy version.'}</p>
      <dl><div><dt>Policy reference</dt><dd>{result.policy_reference || 'None applied'}</dd></div><div><dt>Policy version</dt><dd>{result.policy_version || 'None applied'}</dd></div></dl>
      <div className="h4-actions"><b>Permitted actions</b>{result.permitted_actions?.length ? result.permitted_actions.join(', ') : 'None'}</div>
      <div className="h4-actions"><b>Restricted actions</b>{result.restricted_actions?.length ? result.restricted_actions.join(', ') : 'None'}</div>
      {!!result.escalation_required_actions?.length && <div className="h4-actions"><b>Escalation required</b>{result.escalation_required_actions.join(', ')}</div>}
      {!!result.reason_codes?.length && <div className="h4-reasons"><b>Reason codes</b><ul>{result.reason_codes.map(code => <li key={code}>{code}</li>)}</ul></div>}
      {!!result.action_results?.length && <div className="h4-reasons"><b>Per-action outcomes</b>{result.action_results.map(item => <p key={item.action_type}><strong>{item.action_type}</strong> · {item.decision} · {item.reason_codes.join(', ')}</p>)}</div>}
    </section>}
  </section>
}
