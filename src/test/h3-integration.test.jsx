import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'

const view = {
  agent: 'H3 Care Planning Agent', patient_id: 'PAT-1', persistence_available: false,
  episodes: [], care_team: [], activities: [], follow_ups: [], plan_history: [], limitations: ['Coordination only'],
  agent_context: { h1_risk: { status: 'unavailable' }, h2_adherence: { status: 'unavailable' }, h6_care_team: { status: 'unavailable' } },
  findings: [], missing_information: [], plan: null,
  permissions: { can_create_plan: false, allowed_transitions: [], blocked_reasons: ['Migration 004 not applied'] },
  clinical_decision_made: false, human_review_required: true,
}
const jsonResponse = (payload, status = 200) => ({
  ok: status >= 200 && status < 300, status,
  headers: { get: () => 'application/json' }, json: async () => payload, text: async () => '',
})

describe('H3 Sarah care planning integration', () => {
  it('shows H3 to the limited Nurse/Doctor Sarah panel and calls the authenticated Sarah route', async () => {
    const apiFetch = vi.fn(async url => url.includes('/api/data/patients')
      ? jsonResponse({ rows: [{ patient_id: 'PAT-1', first_name: 'Test', last_name: 'Patient' }] })
      : jsonResponse({ orchestrator: 'sarah', routed_agent: 'H3 Care Planning Agent', result: view }))
    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    expect(screen.getByRole('button', { name: /H2 Adherence Agent/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /H3 Care Planning Agent/i }))
    const patientPicker = await screen.findByLabelText('Patient')
    fireEvent.change(patientPicker, { target: { value: 'PAT-1' } })
    expect(await screen.findByText(/storage is not installed on this database/i)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/sarah/copilot/care-planning/patients/PAT-1', expect.anything())
    expect(screen.getByText(/H3 does not diagnose, prescribe or change treatment/i)).toBeInTheDocument()
  })

  it('surfaces authenticated API failures without fabricating an H3 result', async () => {
    const apiFetch = vi.fn().mockResolvedValue(jsonResponse({ detail: { error: 'Session expired.' } }, 401))
    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /H3 Care Planning Agent/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Patient data is unavailable \(HTTP 401\)/)
  })
})
