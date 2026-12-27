import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, BrainCircuit, CheckCircle2, ClipboardList, History, ListChecks, Plus, RefreshCw, ShieldCheck, Target, Users } from 'lucide-react'
import {
  ACTION_LABELS, PLAN_STATUS_LABELS, REASON_REQUIRED_ACTIONS, TASK_TYPES,
  errorState, formatTimestamp, h3Request, reviewProviderState, toIsoOrNull, unwrapCarePlanView, unwrapSarah, validateReviewSummary,
} from '../utils/h3CarePlan'

function StatusNotice({ state }) {
  if (!state) return null
  const tone = state.kind === 'denied' ? 'h3-denied' : 'h6-error'
  const prefix = state.kind === 'denied' ? 'Permission denied: ' : state.kind === 'stale' ? 'Plan changed: ' : ''
  return <p className={tone} role="alert">{prefix}{state.message}</p>
}

function EvidenceLine({ evidence }) {
  return <small className="h3-evidence">{evidence.source_table} · {evidence.source_record_id} · {evidence.field}: {evidence.value} · {formatTimestamp(evidence.observed_at)}</small>
}

function FindingsList({ findings }) {
  if (!findings.length) return <p className="h1-empty">No coordination findings were derived from the recorded data. This is not a clinical clearance.</p>
  return <ul className="h3-findings">{findings.map(finding => <li key={finding.finding_ref} id={`h3-${finding.finding_ref}`} className={`h3-finding ${finding.coordination_priority}`}>
    <div><span className="h1-factor-ref">{finding.finding_ref}</span><b>{finding.label}</b><span className={`h3-priority ${finding.coordination_priority}`}>{finding.coordination_priority}</span></div>
    {finding.evidence.map((item, index) => <EvidenceLine key={index} evidence={item}/>)}
  </li>)}</ul>
}

function ObjectiveRow({ objective, permissions, busy, onUpdate }) {
  const canChangeStatus = permissions.can_record_objective_status
  return <li className="h3-objective">
    <div><b>{objective.description}</b><small>Entered by {objective.created_by} · {formatTimestamp(objective.created_at)} · human-entered content</small></div>
    {canChangeStatus
      ? <select aria-label="Objective status" value={objective.status} disabled={busy}
        onChange={event => onUpdate(objective.objective_id, { status: event.target.value })}>
        {['ACTIVE', 'ACHIEVED', 'DISCONTINUED'].map(status => <option key={status} value={status}>{status.toLowerCase()}</option>)}
      </select>
      : <span className="h3-chip">{objective.status.toLowerCase()}</span>}
  </li>
}

function TaskRow({ task, objectives, permissions, busy, onStatus }) {
  const [note, setNote] = useState('')
  const objective = objectives.find(item => item.objective_id === task.objective_id)
  const open = ['OPEN', 'IN_PROGRESS'].includes(task.status)
  return <li className={`h3-task ${task.is_overdue ? 'overdue' : ''}`}>
    <div className="h3-task-head"><b>{task.title}</b><span className="h3-chip">{task.status.replaceAll('_', ' ').toLowerCase()}</span></div>
    <small>{task.task_type.replaceAll('_', ' ').toLowerCase()} · {task.assigned_nurse_name ? `${task.assigned_nurse_name} (${task.assigned_nurse_id})` : 'Unassigned'} · Due {formatTimestamp(task.due_at)}{task.is_overdue ? ' · OVERDUE' : ''}</small>
    {objective && <small>Objective: {objective.description}</small>}
    {task.source_table && <small>Linked record: {task.source_table} · {task.source_record_id}</small>}
    <small>{task.origin === 'ai_suggestion_accepted' ? 'Added by staff from an AI suggestion' : 'Entered by staff'} · {task.created_by}{task.completed_by ? ` · completed by ${task.completed_by}` : ''}</small>
    {task.status_note && <small>Note: {task.status_note}</small>}
    {open && (permissions.can_update_tasks || permissions.can_cancel_tasks) && <div className="h3-task-actions">
      {permissions.can_update_tasks && task.status === 'OPEN' && <button type="button" className="secondary" disabled={busy} onClick={() => onStatus(task, 'IN_PROGRESS', note)}>Start</button>}
      {permissions.can_update_tasks && <button type="button" className="secondary" disabled={busy} onClick={() => onStatus(task, 'COMPLETED', note)}>Mark completed</button>}
      {permissions.can_cancel_tasks && <>
        <input aria-label="Task note" placeholder="Note (required to cancel)" value={note} maxLength={1000} onChange={event => setNote(event.target.value)}/>
        <button type="button" className="h1-escalate" disabled={busy || !note.trim()} onClick={() => onStatus(task, 'CANCELLED', note)}>Cancel task</button>
      </>}
    </div>}
  </li>
}

function TaskForm({ view, busy, onSubmit, template }) {
  const plan = view.plan
  const [form, setForm] = useState({ title: '', task_type: 'CARE_ACTIVITY', objective_id: '', assigned_nurse_id: '', due_at: '', link: '' })
  useEffect(() => {
    if (template) setForm(current => ({ ...current, title: template.title, task_type: template.task_type,
      link: template.source_table ? `${template.source_table}|${template.source_record_id}` : '' }))
  }, [template])
  const links = [
    ...view.activities.map(item => ({ value: `therapy_sessions|${item.session_id}`, label: `Session ${item.session_id} · ${item.derived_state}` })),
    ...view.follow_ups.map(item => ({ value: `intervention_cases|${item.intervention_id}`, label: `Follow-up ${item.intervention_id} · ${item.status || 'status not recorded'}` })),
  ]
  function submit(event) {
    event.preventDefault()
    const [source_table, source_record_id] = form.link ? form.link.split('|') : [null, null]
    onSubmit({
      title: form.title, task_type: form.task_type,
      objective_id: form.objective_id || null, assigned_nurse_id: form.assigned_nurse_id || null,
      due_at: toIsoOrNull(form.due_at), source_table, source_record_id,
      origin: template && form.title === template.title ? 'ai_suggestion_accepted' : 'clinician_entered',
      expected_row_version: plan.row_version,
    }, () => setForm({ title: '', task_type: 'CARE_ACTIVITY', objective_id: '', assigned_nurse_id: '', due_at: '', link: '' }))
  }
  const set = key => event => setForm(current => ({ ...current, [key]: event.target.value }))
  return <form className="h3-form" onSubmit={submit} aria-label="Add care-plan task">
    <input aria-label="Task title" placeholder="Task (e.g. confirm next home visit)" value={form.title} maxLength={200} onChange={set('title')} required/>
    <div className="h3-form-row">
      <select aria-label="Task type" value={form.task_type} onChange={set('task_type')}>{TASK_TYPES.map(type => <option key={type} value={type}>{type.replaceAll('_', ' ').toLowerCase()}</option>)}</select>
      <select aria-label="Assigned nurse" value={form.assigned_nurse_id} onChange={set('assigned_nurse_id')}>
        <option value="">Unassigned</option>
        {view.care_team.map(member => <option key={member.assignment_id} value={member.nurse_id}>{member.nurse_name || member.nurse_id} · {member.care_role || 'role not recorded'}</option>)}
      </select>
    </div>
    <div className="h3-form-row">
      <select aria-label="Objective" value={form.objective_id} onChange={set('objective_id')}>
        <option value="">No linked objective</option>
        {plan.objectives.filter(item => item.status === 'ACTIVE').map(item => <option key={item.objective_id} value={item.objective_id}>{item.description.slice(0, 60)}</option>)}
      </select>
      <input aria-label="Due" type="datetime-local" value={form.due_at} onChange={set('due_at')}/>
    </div>
    <select aria-label="Linked source record" value={form.link} onChange={set('link')}>
      <option value="">No linked source record</option>
      {links.map(link => <option key={link.value} value={link.value}>{link.label}</option>)}
    </select>
    <button type="submit" className="secondary" disabled={busy || !form.title.trim()}><Plus size={14}/> Add task</button>
    <small>Tasks can be assigned only to nurses on the H6-approved care team.</small>
  </form>
}

export default function H3CarePlanningAgent({ apiBase, apiFetch }) {
  const [patients, setPatients] = useState([])
  const [patientsState, setPatientsState] = useState({ loading: true, error: '' })
  const [patientId, setPatientId] = useState('')
  const [view, setView] = useState(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null)
  const [success, setSuccess] = useState('')
  const [reason, setReason] = useState('')
  const [objectiveText, setObjectiveText] = useState('')
  const [summary, setSummary] = useState(null)
  const [summaryLoading, setSummaryLoading] = useState(false)
  const [audit, setAudit] = useState(null)
  const [template, setTemplate] = useState(null)

  useEffect(() => {
    let active = true
    async function loadPatients() {
      setPatientsState({ loading: true, error: '' })
      try {
        const response = await apiFetch(`${apiBase}/api/data/patients?limit=50000`)
        const payload = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(payload?.rows)) throw new Error(`Patient data is unavailable (HTTP ${response.status}).`)
        if (active) setPatients(payload.rows.filter(row => typeof row.patient_id === 'string' && row.patient_id.trim()))
        if (active) setPatientsState({ loading: false, error: '' })
      } catch (error) {
        if (active) setPatientsState({ loading: false, error: error.message || 'Unable to load authorised patients.' })
      }
    }
    loadPatients()
    return () => { active = false }
  }, [apiBase, apiFetch])

  const loadView = useCallback(async id => {
    if (!id) return
    setLoading(true); setNotice(null)
    try {
      const payload = await h3Request(apiFetch, apiBase, `/patients/${encodeURIComponent(id)}`)
      setView(unwrapCarePlanView(payload, id))
    } catch (error) {
      setView(null); setNotice(errorState(error))
    } finally {
      setLoading(false)
    }
  }, [apiBase, apiFetch])

  useEffect(() => { setView(null); setSummary(null); setAudit(null); setSuccess(''); setTemplate(null); if (patientId) loadView(patientId) }, [patientId, loadView])

  async function mutate(path, method, body, message, after) {
    setBusy(true); setNotice(null); setSuccess('')
    try {
      const payload = await h3Request(apiFetch, apiBase, path, { method, body })
      const { view: next } = unwrapSarah(payload, patientId)
      setView(next); setSuccess(message); setAudit(null); after?.()
    } catch (error) {
      setNotice(errorState(error))
      if (error.code === 'h3_stale_version') loadView(patientId)
    } finally {
      setBusy(false)
    }
  }

  const plan = view?.plan
  const permissions = view?.permissions
  const activeEpisode = useMemo(() => view?.episodes.find(item => String(item.status || '').toLowerCase() === 'active'), [view])

  function createPlan() {
    if (!activeEpisode) return
    mutate(`/patients/${encodeURIComponent(patientId)}/care-plans`, 'POST', { therapy_episode_id: activeEpisode.therapy_episode_id }, 'Draft care plan created and audited.')
  }
  function addObjective(event) {
    event.preventDefault()
    mutate(`/care-plans/${plan.plan_id}/objectives`, 'POST', { description: objectiveText, expected_row_version: plan.row_version }, 'Objective recorded.', () => setObjectiveText(''))
  }
  function updateObjective(objectiveId, change) {
    mutate(`/care-plans/${plan.plan_id}/objectives/${objectiveId}`, 'PATCH', { ...change, expected_row_version: plan.row_version }, 'Objective updated.')
  }
  function addTask(body, reset) {
    mutate(`/care-plans/${plan.plan_id}/tasks`, 'POST', body, 'Task added to the plan.', () => { reset(); setTemplate(null) })
  }
  function taskStatus(task, status, note) {
    mutate(`/care-plans/${plan.plan_id}/tasks/${task.task_id}/status`, 'POST', { status, note: note || null, expected_row_version: task.row_version }, `Task marked ${status.replaceAll('_', ' ').toLowerCase()}.`)
  }
  function transition(action) {
    mutate(`/care-plans/${plan.plan_id}/transitions`, 'POST', { action, reason: reason.trim() || null, expected_row_version: plan.row_version },
      `${ACTION_LABELS[action]} recorded.`, () => setReason(''))
  }
  async function requestSummary() {
    setSummaryLoading(true); setNotice(null); setSummary(null)
    try {
      const payload = await h3Request(apiFetch, apiBase, `/patients/${encodeURIComponent(patientId)}/review-summary`, { method: 'POST' })
      const { result } = unwrapSarah(payload, patientId)
      setSummary(validateReviewSummary(result, patientId))
    } catch (error) {
      setNotice(errorState(error))
    } finally {
      setSummaryLoading(false)
    }
  }
  async function loadAudit() {
    setNotice(null)
    try {
      const payload = await h3Request(apiFetch, apiBase, `/care-plans/${plan.plan_id}/audit`)
      setAudit(unwrapSarah(payload, patientId).result.entries)
    } catch (error) {
      setNotice(errorState(error))
    }
  }

  const providerState = summary ? reviewProviderState(summary) : null
  const reasonNeeded = permissions?.allowed_transitions.some(action => REASON_REQUIRED_ACTIONS.has(action))

  return <section className="h1-patient-care h3-care-planning" aria-label="H3 Care Planning Agent">
    <div className="h1-intro">
      <span className="h1-kicker"><ClipboardList size={14}/> H3 · CARE PLANNING AGENT</span>
      <h2>Care-plan coordination</h2>
      <p>Organise, review and track an authorised patient's care plan. H3 does not diagnose, prescribe or change treatment; plans take effect only after approval by a second authorised person.</p>
    </div>

    <div className="h1-patient-controls">
      <label htmlFor="h3-patient-select">Patient</label>
      <div>
        <select id="h3-patient-select" value={patientId} disabled={patientsState.loading || loading || busy || !patients.length} onChange={event => setPatientId(event.target.value)}>
          <option value="">{patientsState.loading ? 'Loading authorised patients…' : patients.length ? 'Select a patient' : 'No authorised patients returned'}</option>
          {patients.map(patient => {
            const name = [patient.first_name, patient.last_name].filter(Boolean).join(' ')
            return <option key={patient.patient_id} value={patient.patient_id}>{name ? `${name} · ${patient.patient_id}` : patient.patient_id}</option>
          })}
        </select>
        <button type="button" className="secondary h1-refresh" disabled={!patientId || loading || busy} onClick={() => loadView(patientId)}><RefreshCw size={14} className={loading ? 'spin' : ''}/> Reload</button>
      </div>
      {patientsState.error && <p className="h6-error" role="alert">{patientsState.error}</p>}
    </div>

    <StatusNotice state={notice}/>
    {success && <p className="h6-success" role="status">{success}</p>}
    {loading && <p className="h1-loading" role="status" aria-live="polite">Retrieving the authorised care context through Sarah…</p>}
    {!view && !loading && !notice && <p className="h1-empty">Select an authorised patient to open their care plan.</p>}

    {view && <div className="h1-assessment-result">
      <header className="h1-result-heading">
        <div><span className="h1-kicker">CARE PLAN</span>
          <h3>{patientId}</h3>
          <small>{plan ? `Version ${plan.plan_version} · updated ${formatTimestamp(plan.updated_at)} by ${plan.updated_by}` : 'No open care plan'}</small>
        </div>
        <span className={`h3-plan-status ${plan ? plan.status.toLowerCase() : 'none'}`}>{plan ? PLAN_STATUS_LABELS[plan.status] : 'Not recorded'}</span>
      </header>

      <div className="h1-safety-notice"><ShieldCheck size={16}/><span>Human review is required. Recorded facts, staff-entered plan content and AI suggestions are shown separately. H3 made no clinical decision.</span></div>
      {!view.persistence_available && <p className="h1-data-warning"><AlertTriangle size={14}/> Care-plan storage is not installed on this database. Context and findings are read-only.</p>}
      {permissions.blocked_reasons.map(text => <p key={text} className="h1-data-warning"><AlertTriangle size={14}/> {text}</p>)}

      <section className="h1-limitations" aria-label="Documented care pathway">
        <h4><Target size={15}/> Documented care pathway (source records)</h4>
        {view.episodes.map(episode => <div key={episode.therapy_episode_id} className="h3-episode">
          <b>{episode.therapy_type || 'Therapy type not recorded'} · {episode.clinical_focus || 'focus not recorded'}</b>
          <small>{episode.therapy_episode_id} · tier {episode.care_plan_tier || 'not recorded'} · {episode.status || 'status not recorded'} · {formatTimestamp(episode.start_datetime_utc)} → {formatTimestamp(episode.planned_end_datetime_utc)}</small>
        </div>)}
        {!view.episodes.length && <p className="h1-empty">No therapy episode is recorded.</p>}
      </section>

      <section className="h1-limitations" aria-label="Care team">
        <h4><Users size={15}/> Care team (H6-approved assignments)</h4>
        {view.care_team.map(member => <small key={member.assignment_id}>{member.nurse_name || member.nurse_id} ({member.nurse_id}) · {member.care_role || 'role not recorded'} · {member.visit_frequency || 'frequency not recorded'}</small>)}
        {!view.care_team.length && <p className="h1-empty">{view.agent_context.h6_care_team.message}</p>}
      </section>

      <section className="h1-factor-list" aria-label="Coordination findings">
        <h4>Coordination findings · deterministic <span>{view.findings.length}</span></h4>
        <FindingsList findings={view.findings}/>
      </section>

      {!!view.missing_information.length && <section className="h1-data-warnings" aria-label="Missing information">
        <h4><AlertTriangle size={15}/> Missing or unavailable information</h4>
        <ul>{view.missing_information.map(item => <li key={item.code}>{item.explanation}</li>)}</ul>
      </section>}

      <section className="h1-limitations" aria-label="Other agent context">
        <h4>Agent context</h4>
        <small><b>H1 risk:</b> {view.agent_context.h1_risk.status === 'available'
          ? `${Object.entries(view.agent_context.h1_risk.factor_counts || {}).map(([k, v]) => `${v} ${k}`).join(', ') || 'no'} recorded risk signal(s). ${view.agent_context.h1_risk.message}`
          : view.agent_context.h1_risk.message}</small>
        <small><b>H2 adherence:</b> {view.agent_context.h2_adherence.message}</small>
      </section>

      {!plan && permissions.can_create_plan && <section className="h1-review-actions">
        <h4>Start a care plan</h4>
        <p>Creates a DRAFT anchored to active episode {activeEpisode?.therapy_episode_id}. Objectives and tasks are entered by staff; the plan needs approval by a second authorised person.</p>
        <div><button type="button" className="primary" disabled={busy} onClick={createPlan}><Plus size={14}/> Draft care plan</button></div>
      </section>}

      {plan && <>
        <section className="h1-limitations" aria-label="Care-plan objectives">
          <h4><Target size={15}/> Objectives · staff-entered</h4>
          <ul className="h3-list">{plan.objectives.map(objective => <ObjectiveRow key={objective.objective_id} objective={objective} permissions={permissions} busy={busy} onUpdate={updateObjective}/>)}</ul>
          {!plan.objectives.length && <p className="h1-empty">No objectives recorded. H3 does not generate objectives.</p>}
          {permissions.can_edit_content && <form className="h3-form" onSubmit={addObjective}>
            <input aria-label="New objective" placeholder="Objective agreed by the care team" value={objectiveText} maxLength={500} onChange={event => setObjectiveText(event.target.value)}/>
            <button type="submit" className="secondary" disabled={busy || !objectiveText.trim()}><Plus size={14}/> Add objective</button>
          </form>}
        </section>

        <section className="h1-limitations" aria-label="Care-plan tasks">
          <h4><ListChecks size={15}/> Activities and tasks</h4>
          <ul className="h3-list">{plan.tasks.map(task => <TaskRow key={`${task.task_id}-${task.row_version}`} task={task} objectives={plan.objectives} permissions={permissions} busy={busy} onStatus={taskStatus}/>)}</ul>
          {!plan.tasks.length && <p className="h1-empty">No tasks recorded.</p>}
          {permissions.can_edit_content && <TaskForm view={view} busy={busy} onSubmit={addTask} template={template}/>}
        </section>

        <section className="h1-review-actions" aria-label="Review and approval">
          <h4><CheckCircle2 size={15}/> Review and approval</h4>
          <p>{plan.submitted_by ? `Submitted by ${plan.submitted_by} · ${formatTimestamp(plan.submitted_at)}. ` : ''}{plan.approved_by ? `Last approved by ${plan.approved_by} · ${formatTimestamp(plan.approved_at)}. ` : ''}{plan.status_reason ? `Last reason: ${plan.status_reason}` : ''}</p>
          {reasonNeeded && <input aria-label="Reason" placeholder="Reason (required to return, request review or cancel)" value={reason} maxLength={1000} onChange={event => setReason(event.target.value)}/>}
          <div>{permissions.allowed_transitions.map(action => <button key={action} type="button"
            className={action === 'cancel' ? 'h1-escalate' : action === 'approve' || action === 'activate' ? 'primary' : 'secondary'}
            disabled={busy || (REASON_REQUIRED_ACTIONS.has(action) && !reason.trim())} onClick={() => transition(action)}>{ACTION_LABELS[action]}</button>)}</div>
          {!permissions.allowed_transitions.length && <p>No lifecycle action is available to your role for a plan in this status.</p>}
        </section>
      </>}

      <section className="h1-syntheses" aria-label="AI-assisted review">
        <h4><BrainCircuit size={15}/> AI-assisted review summary</h4>
        <p className="h3-ai-note">Optional. Gemini receives only finding codes and references — no names, identifiers or staff-entered text — and can only organise verified findings. It cannot edit or approve the plan.</p>
        {permissions.can_request_review_summary && <div><button type="button" className="secondary" disabled={summaryLoading || busy} onClick={requestSummary}>
          {summaryLoading ? <><RefreshCw size={14} className="spin"/> Preparing…</> : <><BrainCircuit size={14}/> Prepare review summary</>}</button></div>}
        {summary && <div className="h3-ai-review">
          <span className={`h1-ai-status ${providerState.kind}`}>{providerState.kind === 'available' ? <CheckCircle2 size={14}/> : <AlertTriangle size={14}/>}{providerState.label}</span>
          {summary.ai_review ? <>
            <p className="h3-ai-label">{summary.ai_review.content_label}</p>
            {summary.ai_review.themes.map(theme => <article key={theme.theme_code}><b>{theme.title}</b><p>{theme.explanation}</p>
              <small>Findings: {theme.finding_refs.map(ref => <a key={ref} href={`#h3-${ref}`}>{ref}</a>)}</small></article>)}
            {summary.ai_review.suggestions.map((item, index) => <article key={`${item.finding_ref}-${item.action_code}-${index}`} className="h3-suggestion">
              <span className="h3-ai-tag">AI SUGGESTION · {item.finding_ref}</span><p>{item.suggestion}</p>
              {item.task_template && permissions.can_edit_content && <button type="button" className="secondary" onClick={() => setTemplate({ ...item.task_template })}>Use as draft task…</button>}
            </article>)}
          </> : <p className="h1-empty">No AI output is shown. The deterministic findings above are unaffected.</p>}
        </div>}
      </section>

      {plan && <section className="h1-limitations" aria-label="Audit history">
        <h4><History size={15}/> Audit history</h4>
        {!audit && <div><button type="button" className="secondary" onClick={loadAudit}>Show audit history</button></div>}
        {audit && <ul className="h3-audit">{audit.map(entry => <li key={entry.audit_id}><b>{entry.action.replace('H3_', '').replaceAll('_', ' ').toLowerCase()}</b> · {entry.performed_by} · {formatTimestamp(entry.event_datetime_utc)}</li>)}</ul>}
      </section>}

      {!!view.plan_history.length && <section className="h1-limitations" aria-label="Previous plans">
        <h4>Previous plans</h4>
        {view.plan_history.map(item => <small key={item.plan_id}>{PLAN_STATUS_LABELS[item.status]} · version {item.plan_version} · {formatTimestamp(item.updated_at)}</small>)}
      </section>}

      <section className="h1-limitations"><h4>Limitations</h4><ul>{view.limitations.map(text => <li key={text}>{text}</li>)}</ul></section>
    </div>}
  </section>
}
