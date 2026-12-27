import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, BrainCircuit, CheckCircle2, Clock3, RefreshCw, ShieldCheck } from 'lucide-react'
import { h1ProviderState, validateH1Assessment } from '../utils/h1Assessment'

async function readJson(response, service) {
  const contentType = response.headers.get('content-type') || ''
  if (!contentType.includes('application/json')) {
    await response.text()
    throw new Error(`${service} returned a non-JSON response (HTTP ${response.status}).`)
  }
  try { return await response.json() }
  catch { throw new Error(`${service} returned invalid JSON (HTTP ${response.status}).`) }
}

function responseError(payload, fallback) {
  const detail = payload?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(item => item.msg).filter(Boolean).join('; ') || fallback
  if (detail && typeof detail === 'object') return detail.error || detail.message || detail.reason || fallback
  return payload?.error || payload?.message || fallback
}

function formatTimestamp(value) {
  if (!value) return 'Timestamp unavailable'
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? 'Timestamp unavailable' : date.toLocaleString()
}

function EvidenceList({ factor }) {
  return <ul className="h1-evidence-list" aria-label={`Evidence for ${factor.factor_ref}`}>
    {factor.evidence.map((evidence, index) => <li key={`${evidence.source_table}-${evidence.source_record_id}-${evidence.field}-${index}`}>
      <div><b>{evidence.source_table}</b> · record {evidence.source_record_id} · {evidence.field}</div>
      <p>{evidence.value}</p>
      <small><Clock3 size={12}/> {formatTimestamp(evidence.observed_at)} · Data quality: {evidence.data_quality.replaceAll('_', ' ')}</small>
    </li>)}
  </ul>
}

function FactorCard({ factor, explanation }) {
  return <article className={`h1-factor h1-priority-${factor.priority}`} id={`h1-${factor.factor_ref}`}>
    <header>
      <span className="h1-factor-ref">{factor.factor_ref}</span>
      <div><b>{factor.label}</b><small>{factor.category.replaceAll('_', ' ')}</small></div>
      <span className={`h1-priority ${factor.priority}`}>{factor.priority}</span>
    </header>
    {factor.conflict_detected && <p className="h1-data-warning"><AlertTriangle size={14}/> Conflicting source values; priority is not assigned from these conflicting records.</p>}
    {explanation && <div className="h1-factor-explanation"><b>Evidence-grounded interpretation</b><p>{explanation.explanation}</p>
      <small>Evidence links: {explanation.evidence_refs.map(ref => <a key={ref} href={`#h1-${ref}`}>{ref}</a>)}</small>
    </div>}
    <EvidenceList factor={factor}/>
  </article>
}

export default function H1PatientCareAgent({ apiBase, apiFetch }) {
  const [patients, setPatients] = useState([])
  const [patientsLoading, setPatientsLoading] = useState(true)
  const [patientsError, setPatientsError] = useState('')
  const [refreshPatients, setRefreshPatients] = useState(0)
  const [patientId, setPatientId] = useState('')
  const [assessment, setAssessment] = useState(null)
  const [assessmentError, setAssessmentError] = useState('')
  const [assessmentLoading, setAssessmentLoading] = useState(false)
  const [reviewStatus, setReviewStatus] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [reviewLoading, setReviewLoading] = useState(false)

  useEffect(() => {
    let active = true
    async function loadPatients() {
      setPatientsLoading(true)
      setPatientsError('')
      setPatients([])
      setPatientId('')
      setAssessment(null)
      setAssessmentError('')
      setReviewStatus('')
      try {
        const response = await apiFetch(`${apiBase}/api/data/patients?limit=50000`)
        const payload = await readJson(response, 'Patient data service')
        if (!response.ok) throw new Error(responseError(payload, `Patient data is unavailable (HTTP ${response.status}).`))
        if (!Array.isArray(payload.rows)) throw new Error('Patient data service returned an invalid patient list.')
        if (active) {
          setPatients(payload.rows.filter(patient => typeof patient.patient_id === 'string' && patient.patient_id.trim()))
        }
      } catch (error) {
        if (active) setPatientsError(error.message || 'Unable to load patients from the authenticated application API.')
      } finally {
        if (active) setPatientsLoading(false)
      }
    }
    loadPatients()
    return () => { active = false }
  }, [apiBase, refreshPatients])

  const selectedPatient = useMemo(
    () => patients.find(patient => patient.patient_id === patientId),
    [patients, patientId],
  )
  const providerState = assessment ? h1ProviderState(assessment) : null
  const explanationsByFactor = new Map(
    assessment?.reasoning?.factor_explanations?.flatMap(explanation =>
      explanation.factor_refs.map(ref => [ref, explanation])) || [],
  )
  const factors = assessment?.factors || []
  const orderedFactors = ['vertex_ai', 'gemini_ai'].includes(assessment?.mode)
    ? assessment.reasoning.contextual_priority_refs.map(ref => factors.find(factor => factor.factor_ref === ref)).filter(Boolean)
    : factors

  async function createAssessment() {
    if (!patientId || assessmentLoading) return
    setAssessment(null)
    setAssessmentError('')
    setReviewStatus('')
    setReviewError('')
    setAssessmentLoading(true)
    try {
      const response = await apiFetch(`${apiBase}/api/sarah/copilot/patient-care/assessments`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ patient_id: patientId }),
      })
      const payload = await readJson(response, 'Sarah Patient Care Agent')
      if (!response.ok) throw new Error(responseError(payload, `Assessment failed (HTTP ${response.status}).`))
      if (payload.orchestrator !== 'sarah' || payload.routed_agent !== 'H1 Patient Care Agent') {
        throw new Error('Sarah did not confirm routing this request to H1.')
      }
      setAssessment(validateH1Assessment(payload.assessment, patientId))
    } catch (error) {
      setAssessmentError(error.message || 'H1 could not complete the assessment.')
    } finally {
      setAssessmentLoading(false)
    }
  }

  async function submitReview(status) {
    if (!assessment || reviewLoading || reviewStatus) return
    setReviewLoading(true)
    setReviewError('')
    try {
      const response = await apiFetch(
        `${apiBase}/api/sarah/copilot/patient-care/patients/${encodeURIComponent(patientId)}/assessments/${encodeURIComponent(assessment.assessment_id)}/review`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status }),
        },
      )
      const payload = await readJson(response, 'Sarah Patient Care review service')
      if (!response.ok) throw new Error(responseError(payload, `Review action failed (HTTP ${response.status}).`))
      const result = payload.result
      if (payload.orchestrator !== 'sarah'
        || payload.routed_agent !== 'H1 Patient Care Agent'
        || result?.recorded !== true
        || result?.patient_id !== patientId
        || result?.assessment_id !== assessment.assessment_id
        || result?.review_status !== status) {
        throw new Error('Sarah did not confirm that H1 recorded the review action.')
      }
      setReviewStatus(status)
    } catch (error) {
      setReviewError(error.message || 'H1 could not record the review action.')
    } finally {
      setReviewLoading(false)
    }
  }

  return <section className="h1-patient-care" aria-label="H1 Patient Care Agent">
    <div className="h1-intro">
      <span className="h1-kicker"><ShieldCheck size={14}/> H1 · PATIENT CARE AGENT</span>
      <h2>Patient risk assessment</h2>
      <p>Review source-linked signals for one authorised patient. H1 supports clinical review; it does not diagnose, prescribe, or make care decisions.</p>
    </div>

    <div className="h1-patient-controls">
      <label htmlFor="h1-patient-select">Patient</label>
      <div>
        <select id="h1-patient-select" value={patientId} disabled={patientsLoading || assessmentLoading || Boolean(patientsError) || !patients.length}
          onChange={event => { setPatientId(event.target.value); setAssessment(null); setAssessmentError(''); setReviewStatus('') }}>
          <option value="">{patientsLoading ? 'Loading authorised patients…' : patients.length ? 'Select a patient' : 'No authorised patients returned'}</option>
          {patients.map(patient => {
            const name = [patient.first_name, patient.last_name].filter(Boolean).join(' ')
            return <option key={patient.patient_id} value={patient.patient_id}>
              {name ? `${name} · ${patient.patient_id}` : patient.patient_id}
            </option>
          })}
        </select>
        <button type="button" className="secondary h1-refresh" disabled={patientsLoading || assessmentLoading}
          onClick={() => setRefreshPatients(value => value + 1)} aria-label="Refresh patient list">
          <RefreshCw size={14} className={patientsLoading ? 'spin' : ''}/> Refresh
        </button>
      </div>
      {patientsError && <p className="h6-error" role="alert">{patientsError}</p>}
      {!patientsLoading && !patientsError && !patients.length && <p className="h1-empty">No patients were returned for this signed-in role.</p>}
      <button type="button" className="primary h1-assess" disabled={!patientId || assessmentLoading}
        onClick={createAssessment}>
        {assessmentLoading ? <><RefreshCw size={15} className="spin"/> Assessing…</> : <><BrainCircuit size={15}/> Assess selected patient</>}
      </button>
    </div>

    {assessmentError && <p className="h6-error" role="alert">{assessmentError}</p>}
    {assessmentLoading && <p className="h1-loading" role="status" aria-live="polite">Retrieving authorised patient context and evaluating H1 signals… Gemini status will be reported from the API response.</p>}
    {!assessment && !assessmentLoading && !assessmentError && patients.length > 0 && !patientId
      && <p className="h1-empty">Select an authorised patient to request an assessment.</p>}

    {assessment && <div className="h1-assessment-result">
      <header className="h1-result-heading">
        <div><span className="h1-kicker">ASSESSMENT RESULT</span>
          <h3>{selectedPatient ? [selectedPatient.first_name, selectedPatient.last_name].filter(Boolean).join(' ') || patientId : patientId}</h3>
          <small>{patientId} · Assessed {formatTimestamp(assessment.assessed_at)}</small>
        </div>
        <span className={`h1-ai-status ${providerState.kind}`}>
          {providerState.kind === 'available' ? <CheckCircle2 size={14}/> : <AlertTriangle size={14}/>}
          {providerState.label}
        </span>
      </header>

      <div className="h1-safety-notice"><ShieldCheck size={16}/>
        <span>Human review is required. H1 made no clinical decision. This response is not a saved report; the backend records minimal audit events only.</span>
      </div>

      {!!assessment.data_quality_warnings.length && <section className="h1-data-warnings" aria-label="Data quality warnings">
        <h4><AlertTriangle size={15}/> Missing or unavailable context</h4>
        <ul>{assessment.data_quality_warnings.map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}</ul>
      </section>}

      {!!assessment.reasoning?.signal_syntheses?.length && <section className="h1-syntheses">
        <h4><BrainCircuit size={15}/> Cross-signal synthesis · human review only</h4>
        {assessment.reasoning.signal_syntheses.map((synthesis, index) => <article key={`${synthesis.explanation_code}-${index}`}>
          <p>{synthesis.explanation}</p>
          <small>Signals: {synthesis.factor_refs.map(ref => <a key={ref} href={`#h1-${ref}`}>{ref}</a>)}</small>
        </article>)}
      </section>}

      <section className="h1-factor-list" aria-label="Evidence-linked risk factors">
        <h4>Evidence-linked risk factors <span>{factors.length}</span></h4>
        {orderedFactors.map(factor => <FactorCard key={factor.factor_ref} factor={factor}
          explanation={explanationsByFactor.get(factor.factor_ref)}/>)}
        {!factors.length && <p className="h1-empty">No risk factors were returned. This is not a clinical clearance; review the data-quality limitations.</p>}
      </section>

      {!!assessment.reasoning?.missing_context?.length && <section className="h1-data-warnings">
        <h4>Gemini-referenced missing context</h4>
        <ul>{assessment.reasoning.missing_context.map((item, index) => <li key={`${item.explanation_code}-${index}`}>{item.explanation}</li>)}</ul>
      </section>}

      {!!assessment.limitations.length && <section className="h1-limitations">
        <h4>Assessment limitations</h4>
        <ul>{assessment.limitations.map((limitation, index) => <li key={`${limitation}-${index}`}>{limitation}</li>)}</ul>
      </section>}

      <section className="h1-review-actions" aria-label="Human review actions">
        <h4>Authorised human review</h4>
        <p>Choose the appropriate review action. It is recorded as an audit event; it does not change treatment or the care plan.</p>
        <div>
          <button type="button" className="secondary" disabled={reviewLoading || Boolean(reviewStatus)}
            onClick={() => submitReview('reviewed')}>{reviewLoading ? 'Recording…' : 'Mark reviewed'}</button>
          <button type="button" className="h1-escalate" disabled={reviewLoading || Boolean(reviewStatus)}
            onClick={() => submitReview('escalation_requested')}>Request escalation</button>
        </div>
        {reviewError && <p className="h6-error" role="alert">{reviewError}</p>}
        {reviewStatus && <p className="h6-success" role="status">
          {reviewStatus === 'reviewed' ? 'Review action recorded.' : 'Escalation request recorded.'} The full assessment is not retained for later retrieval.
        </p>}
      </section>
    </div>}
  </section>
}
