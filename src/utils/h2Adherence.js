export function validateH2Availability(payload) {
  if (!payload || typeof payload !== 'object'
    || payload.orchestrator !== 'sarah'
    || payload.routed_agent !== 'H2 Adherence Agent'
    || payload.agent !== 'H2 Adherence Agent'
    || payload.status !== 'unavailable'
    || payload.assessment_available !== false
    || !['not_configured', 'configured'].includes(payload.evidence_source_status)
    || !['medication_evidence_source_not_configured', 'h2_assessment_policy_not_approved'].includes(payload.reason_code)
    || payload.clinical_conclusion !== null
    || typeof payload.message !== 'string'
    || !payload.message.trim()) {
    throw new Error('Sarah returned an invalid H2 availability response.')
  }
  return payload
}

export function h2ResponseError(payload, fallback) {
  const detail = payload?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    return detail.error || detail.message || fallback
  }
  return payload?.error || payload?.message || fallback
}
