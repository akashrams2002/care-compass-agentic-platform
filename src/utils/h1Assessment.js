const priorities = new Set(['critical', 'high', 'moderate', 'low', 'unspecified'])
const evidenceQualities = new Set(['recorded', 'timestamp_unavailable', 'conflicting'])
const providerErrors = new Set([
  'configuration_incomplete',
  'authentication_failed',
  'quota_exhausted',
  'timeout',
  'provider_unavailable',
  'invalid_response',
  'context_limit',
])

function isString(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function assertReasoningReferences(reasoning, factorRefs) {
  if (!Array.isArray(reasoning.factor_explanations)
    || !Array.isArray(reasoning.signal_syntheses)
    || !Array.isArray(reasoning.missing_context)) {
    throw new Error('H1 returned an invalid reasoning response.')
  }
  const explanations = [
    ...reasoning.factor_explanations,
    ...reasoning.signal_syntheses,
    ...reasoning.missing_context,
  ]
  for (const explanation of explanations) {
    if (!isString(explanation.explanation)
      || !isString(explanation.explanation_code)
      || !Array.isArray(explanation.factor_refs)
      || !Array.isArray(explanation.evidence_refs)
      || explanation.factor_refs.some(ref => !factorRefs.has(ref))
      || explanation.evidence_refs.some(ref => !factorRefs.has(ref))
      || (explanation.factor_refs.length > 0 && explanation.evidence_refs.length === 0)) {
      throw new Error('H1 returned reasoning that refers to unsupported evidence.')
    }
  }
  const interpretedRefs = reasoning.factor_explanations.flatMap(item => item.factor_refs)
  if (interpretedRefs.length !== factorRefs.size
    || new Set(interpretedRefs).size !== factorRefs.size
    || interpretedRefs.some(ref => !factorRefs.has(ref))
    || reasoning.signal_syntheses.some(item => item.factor_refs.length < 2)
    || reasoning.missing_context.some(item => item.factor_refs.length !== 0 || item.evidence_refs.length !== 0)) {
    throw new Error('H1 returned incomplete or invalid structured reasoning.')
  }
  if (!Array.isArray(reasoning.contextual_priority_refs)
    || reasoning.contextual_priority_refs.length !== factorRefs.size
    || new Set(reasoning.contextual_priority_refs).size !== factorRefs.size
    || reasoning.contextual_priority_refs.some(ref => !factorRefs.has(ref))) {
    throw new Error('H1 returned an invalid contextual review order.')
  }
}

export function validateH1Assessment(payload, expectedPatientId) {
  if (!payload || typeof payload !== 'object'
    || payload.patient_id !== expectedPatientId
    || !isString(payload.assessment_id)
    || typeof payload.assessed_at !== 'string'
    || !Array.isArray(payload.factors)
    || !Array.isArray(payload.limitations) || payload.limitations.some(item => !isString(item))
    || !Array.isArray(payload.data_quality_warnings) || payload.data_quality_warnings.some(item => !isString(item))
    || (payload.provider_error_code !== null && !providerErrors.has(payload.provider_error_code))
    || payload.clinical_decision_made !== false
    || payload.human_review_required !== true) {
    throw new Error('H1 returned an invalid or mismatched assessment.')
  }

  const factorRefs = new Set()
  for (const factor of payload.factors) {
    if (!factor || !isString(factor.factor_ref) || factorRefs.has(factor.factor_ref)
      || !isString(factor.label) || !isString(factor.category)
      || !priorities.has(factor.priority) || factor.review_status !== 'human_review_required'
      || typeof factor.conflict_detected !== 'boolean'
      || !Array.isArray(factor.conflict_evidence_refs)
      || factor.conflict_evidence_refs.some(ref => !isString(ref))
      || !Array.isArray(factor.evidence)
      || factor.evidence.length === 0
      || factor.evidence.some(evidence => (
        !isString(evidence.source_table)
        || !isString(evidence.source_record_id)
        || !isString(evidence.field)
        || !isString(evidence.value)
        || !evidenceQualities.has(evidence.data_quality)
        || (evidence.observed_at !== null && typeof evidence.observed_at !== 'string')
      ))) {
      throw new Error('H1 returned an invalid risk factor or evidence record.')
    }
    factorRefs.add(factor.factor_ref)
  }
  for (const factor of payload.factors) {
    if (factor.conflict_evidence_refs.some(ref => !factorRefs.has(ref))) {
      throw new Error('H1 returned conflicting evidence links that are not in the assessment.')
    }
  }

  const liveProvider = payload.mode === 'vertex_ai'
    ? 'vertex_ai'
    : payload.mode === 'gemini_ai'
      ? 'developer_api'
      : null
  if (liveProvider) {
    if (payload.provider_status !== 'available'
      || payload.agent_status !== 'complete'
      || payload.reasoning?.provider !== liveProvider
      || payload.reasoning?.status !== 'complete'
      || payload.agent_capabilities?.provider !== liveProvider
      || (payload.agent_capabilities?.model !== null && !isString(payload.agent_capabilities?.model))
      || !isString(payload.agent_capabilities?.configured_model)) {
      throw new Error('H1 returned inconsistent live Gemini provenance; no live AI result can be shown.')
    }
    assertReasoningReferences(payload.reasoning, factorRefs)
  } else if (payload.mode === 'mock') {
    if (payload.provider_status !== 'mock_mode'
      || payload.agent_status !== 'test_only'
      || payload.reasoning?.provider !== 'mock'
      || payload.reasoning?.status !== 'mock') {
      throw new Error('H1 returned inconsistent mock-mode status.')
    }
    assertReasoningReferences(payload.reasoning, factorRefs)
  } else if (payload.mode === 'vertex_unavailable' || payload.mode === 'gemini_unavailable') {
    if (!['not_configured', 'unavailable'].includes(payload.provider_status)
      || payload.agent_status !== 'degraded'
      || payload.reasoning !== null
      || !providerErrors.has(payload.provider_error_code)) {
      throw new Error('H1 returned inconsistent degraded-provider status.')
    }
  } else {
    throw new Error('H1 returned an unsupported assessment mode.')
  }

  return payload
}

export function h1ProviderState(assessment) {
  if (assessment.mode === 'vertex_ai') {
    return {
      label: `Vertex AI · ${assessment.agent_capabilities?.model || 'reasoning completed'}`,
      kind: 'available',
    }
  }
  if (assessment.mode === 'gemini_ai') {
    return {
      label: `Gemini Developer API · ${assessment.agent_capabilities.model || 'returned model version unavailable'} (requested ${assessment.agent_capabilities.configured_model})`,
      kind: 'available',
    }
  }
  if (assessment.mode === 'mock') {
    return { label: 'Mock mode — no live Gemini request was made', kind: 'mock' }
  }
  const reason = assessment.provider_error_code
    ? ` (${assessment.provider_error_code.replaceAll('_', ' ')})`
    : ''
  const provider = assessment.mode === 'gemini_unavailable' ? 'Gemini Developer API' : 'Vertex AI'
  return {
    label: `${provider} unavailable — deterministic assessment only${reason}`,
    kind: 'degraded',
  }
}
