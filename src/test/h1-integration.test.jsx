import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'
import { h1ProviderState, validateH1Assessment } from '../utils/h1Assessment'

function degradedAssessment() {
  return {
    assessment_id: '00000000-0000-0000-0000-000000000001',
    patient_id: 'P-1',
    assessed_at: '2026-12-22T08:00:00Z',
    mode: 'gemini_unavailable',
    provider_status: 'not_configured',
    agent_status: 'degraded',
    provider_error_code: 'configuration_incomplete',
    factors: [],
    reasoning: null,
    agent_capabilities: null,
    limitations: ['Source-recorded signals only.'],
    data_quality_warnings: [],
    clinical_decision_made: false,
    human_review_required: true,
  }
}

function jsonResponse(payload, status = 200) {
  return { ok: status >= 200 && status < 300, status, headers: { get: () => 'application/json' }, json: async () => payload }
}

describe('H1 integration', () => {
  it('validates degraded Gemini state without presenting it as a live model result', () => {
    const assessment = validateH1Assessment(degradedAssessment(), 'P-1')
    expect(h1ProviderState(assessment)).toMatchObject({ kind: 'degraded' })
    expect(h1ProviderState(assessment).label).toContain('deterministic assessment only')
  })

  it('rejects assessments with mismatched patients or unsupported evidence links', () => {
    expect(() => validateH1Assessment(degradedAssessment(), 'P-2')).toThrow(/invalid or mismatched/)
    const payload = degradedAssessment()
    payload.mode = 'mock'
    payload.provider_status = 'mock_mode'
    payload.agent_status = 'test_only'
    payload.reasoning = { provider: 'mock', status: 'mock', factor_explanations: [], signal_syntheses: [], missing_context: [], contextual_priority_refs: ['unknown'] }
    expect(() => validateH1Assessment(payload, 'P-1')).toThrow(/invalid contextual review order/)
  })

  it('routes the existing Sarah Patient Care workspace to authenticated H1 APIs', async () => {
    const apiFetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ rows: [{ patient_id: 'P-1', first_name: 'Casey', last_name: 'Lane' }] }))
      .mockResolvedValueOnce(jsonResponse({ orchestrator: 'sarah', routed_agent: 'H1 Patient Care Agent', assessment: degradedAssessment() }))
      .mockResolvedValueOnce(jsonResponse({ orchestrator: 'sarah', routed_agent: 'H1 Patient Care Agent', result: {
        assessment_id: '00000000-0000-0000-0000-000000000001', patient_id: 'P-1', review_status: 'reviewed', recorded: true,
      } }))

    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} onRefresh={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /Patient Care Agent/i }))

    await screen.findByRole('option', { name: /Casey Lane/ })
    fireEvent.change(screen.getByLabelText('Patient'), { target: { value: 'P-1' } })
    fireEvent.click(screen.getByRole('button', { name: /Assess selected patient/i }))

    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith(
      '/api/sarah/copilot/patient-care/assessments',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ patient_id: 'P-1' }) }),
    ))
    expect(await screen.findByText(/Gemini Developer API unavailable/)).toBeInTheDocument()
    expect(screen.getByText(/Human review is required/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Mark reviewed' }))
    expect(await screen.findByText(/Review action recorded/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenLastCalledWith(
      '/api/sarah/copilot/patient-care/patients/P-1/assessments/00000000-0000-0000-0000-000000000001/review',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ status: 'reviewed' }) }),
    )
  })
})
