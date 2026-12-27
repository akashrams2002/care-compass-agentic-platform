import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'
import { validateH2Availability } from '../utils/h2Adherence'

const unavailable = {
  agent: 'H2 Adherence Agent',
  status: 'unavailable',
  assessment_available: false,
  evidence_source_status: 'not_configured',
  reason_code: 'medication_evidence_source_not_configured',
  clinical_conclusion: null,
  message: 'No approved medication-order and medication-taking evidence source is configured. H2 cannot assess adherence.',
}

function jsonResponse(payload, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload }
}

describe('H2 Sarah integration', () => {
  it('accepts only a clear unavailable, no-conclusion response', () => {
    expect(validateH2Availability({ ...unavailable, orchestrator: 'sarah', routed_agent: 'H2 Adherence Agent' })).toMatchObject({
      assessment_available: false,
      clinical_conclusion: null,
    })
    expect(() => validateH2Availability({ ...unavailable, assessment_available: true })).toThrow(/invalid H2 availability/)
  })

  it('shows H2 as unavailable inside the restricted Sarah panel without other agent actions', async () => {
    const apiFetch = vi.fn().mockResolvedValue(jsonResponse({
      ...unavailable,
      orchestrator: 'sarah',
      routed_agent: 'H2 Adherence Agent',
    }))

    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    expect(screen.getByRole('button', { name: /H2 Adherence Agent/i })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Patient Care Agent/i })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /H2 Adherence Agent/i }))

    expect(await screen.findByText('Assessment unavailable')).toBeInTheDocument()
    expect(screen.getByText(/No adherence conclusion was made/)).toBeInTheDocument()
    expect(screen.getByText(/Missing records are not interpreted as non-adherence/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/sarah/copilot/adherence/status')
    expect(screen.queryByRole('button', { name: /review|escalat|recommend/i })).not.toBeInTheDocument()
  })

  it('shows status errors from the authenticated API rather than a fabricated fallback', async () => {
    const apiFetch = vi.fn().mockResolvedValue(jsonResponse({ detail: { error: 'Session expired.' } }, 401))
    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /H2 Adherence Agent/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Session expired.')
  })
})
