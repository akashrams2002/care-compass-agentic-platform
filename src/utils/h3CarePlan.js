export const H3_AGENT = 'H3 Care Planning Agent'
export const H3_BASE_PATH = '/api/sarah/copilot/care-planning'

export const PLAN_STATUS_LABELS = {
  DRAFT: 'Draft',
  PENDING_REVIEW: 'Pending review',
  APPROVED: 'Approved',
  ACTIVE: 'Active',
  REVIEW_REQUIRED: 'Review required',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
}

export const ACTION_LABELS = {
  submit: 'Submit for review',
  return_for_changes: 'Return for changes',
  approve: 'Approve plan',
  activate: 'Activate plan',
  request_review: 'Request review',
  complete: 'Complete plan',
  cancel: 'Cancel plan',
}

export const REASON_REQUIRED_ACTIONS = new Set(['return_for_changes', 'request_review', 'cancel'])
export const TASK_TYPES = ['CARE_ACTIVITY', 'FOLLOW_UP', 'COORDINATION', 'DOCUMENTATION']
const PLAN_STATUSES = Object.keys(PLAN_STATUS_LABELS)
const PRIORITIES = ['attention', 'review', 'information']

function fail(message) {
  throw new Error(message)
}

export function h3ResponseError(payload, fallback) {
  const detail = payload?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(item => item?.msg).filter(Boolean).join('; ') || fallback
  if (detail && typeof detail === 'object') return detail.error || detail.message || fallback
  return payload?.error || payload?.message || fallback
}

export function validateCarePlanView(view, patientId) {
  if (!view || typeof view !== 'object'
    || view.agent !== H3_AGENT
    || view.patient_id !== patientId
    || view.clinical_decision_made !== false
    || view.human_review_required !== true
    || !Array.isArray(view.findings)
    || !Array.isArray(view.missing_information)
    || !Array.isArray(view.episodes)
    || !Array.isArray(view.care_team)
    || !Array.isArray(view.activities)
    || !Array.isArray(view.follow_ups)
    || !Array.isArray(view.limitations)
    || !view.permissions || !Array.isArray(view.permissions.allowed_transitions)) {
    fail('Sarah returned an invalid H3 care-plan response.')
  }
  if (view.plan !== null && (typeof view.plan !== 'object' || !PLAN_STATUSES.includes(view.plan.status)
    || !Array.isArray(view.plan.objectives) || !Array.isArray(view.plan.tasks))) {
    fail('Sarah returned an invalid H3 care plan.')
  }
  for (const finding of view.findings) {
    if (!PRIORITIES.includes(finding?.coordination_priority) || !Array.isArray(finding.evidence)
      || finding.review_status !== 'human_review_required') {
      fail('Sarah returned an invalid H3 finding.')
    }
  }
  return view
}

export function unwrapSarah(payload, patientId) {
  if (!payload || payload.orchestrator !== 'sarah' || payload.routed_agent !== H3_AGENT) {
    fail('Sarah did not confirm routing this request to H3.')
  }
  const result = payload.result
  if (result && result.care_plan) {
    return { result: result.result, view: validateCarePlanView(result.care_plan, patientId) }
  }
  return { result, view: null }
}

export function unwrapCarePlanView(payload, patientId) {
  const { result } = unwrapSarah(payload, patientId)
  return validateCarePlanView(result, patientId)
}

export function validateReviewSummary(summary, patientId) {
  if (!summary || summary.patient_id !== patientId
    || summary.clinical_decision_made !== false
    || summary.human_review_required !== true
    || !['mock', 'gemini_ai', 'gemini_unavailable'].includes(summary.mode)
    || !Array.isArray(summary.findings)) {
    fail('Sarah returned an invalid H3 review summary.')
  }
  if (summary.ai_review !== null && summary.ai_review !== undefined) {
    if (!['developer_api', 'mock'].includes(summary.ai_review.provider)
      || !String(summary.ai_review.content_label || '').includes('Not approved care-plan content')
      || !Array.isArray(summary.ai_review.suggestions)
      || summary.ai_review.suggestions.some(item => item.status !== 'suggestion_requires_human_decision')) {
      fail('Sarah returned an unlabelled or invalid AI review.')
    }
  }
  return summary
}

export function reviewProviderState(summary) {
  if (summary.mode === 'mock') return { kind: 'mock', label: 'Local mock mode · not a live model' }
  if (summary.mode === 'gemini_ai') return { kind: 'available', label: `Gemini organised the findings${summary.agent_capabilities?.model ? ` · ${summary.agent_capabilities.model}` : ''}` }
  const reason = summary.provider_error_code ? summary.provider_error_code.replaceAll('_', ' ') : 'unavailable'
  return { kind: 'degraded', label: `AI unavailable (${reason}) · deterministic findings only` }
}

export async function h3Request(apiFetch, apiBase, path, { method = 'GET', body } = {}) {
  const response = await apiFetch(`${apiBase}${H3_BASE_PATH}${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const contentType = response.headers.get('content-type') || ''
  let payload = null
  if (contentType.includes('application/json')) {
    try { payload = await response.json() } catch { payload = null }
  } else {
    await response.text()
  }
  if (!response.ok) {
    const error = new Error(h3ResponseError(payload, `H3 request failed (HTTP ${response.status}).`))
    error.status = response.status
    error.code = payload?.detail?.code
    throw error
  }
  if (!payload) throw new Error(`H3 returned a non-JSON response (HTTP ${response.status}).`)
  return payload
}

export function errorState(error) {
  if (error?.status === 403) return { kind: 'denied', message: error.message || 'Your role is not permitted to perform this action.' }
  if (error?.status === 404) return { kind: 'not_found', message: error.message || 'Not found or outside your authorised scope.' }
  if (error?.status === 409 && error.code === 'h3_stale_version') return { kind: 'stale', message: error.message }
  if (error?.status === 503) return { kind: 'unavailable', message: error.message }
  return { kind: 'error', message: error?.message || 'H3 request failed.' }
}

export function formatTimestamp(value) {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? 'Not recorded' : date.toLocaleString()
}

export function toIsoOrNull(localValue) {
  if (!localValue) return null
  const date = new Date(localValue)
  return Number.isNaN(date.valueOf()) ? null : date.toISOString()
}
