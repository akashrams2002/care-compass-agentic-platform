import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'

const response = payload => ({ ok: true, status: 200, json: async () => payload })

describe('H4 Sarah eligibility integration', () => {
  it('calls the existing authenticated endpoint and clearly renders needs_review with no permitted actions', async () => {
    const result = {
      evaluation_id: 'E1', evaluated_at_utc: '2026-12-22T00:00:00Z', patient_id: 'PAT-1',
      care_plan_tier: 'tier-1', encounter_type: 'home-care', decision: 'needs_review',
      permitted_actions: [], restricted_actions: [], escalation_required_actions: [],
      action_results: [{ action_type: 'schedule', decision: 'needs_review', reason_codes: ['POLICY_REGISTRY_EMPTY'], rationale: 'No active approved policy.' }],
      reason_codes: ['POLICY_REGISTRY_EMPTY'], policy_reference: null, policy_version: null, escalation_required: true,
    }
    const apiFetch = vi.fn(async (url, options) => {
      if (url.includes('/api/data/patients')) return response({ rows: [{ patient_id: 'PAT-1', first_name: 'Test' }] })
      if (url.includes('/api/data/therapy_episodes')) return response({ rows: [{ patient_id: 'PAT-1', therapy_episode_id: 'EP-1', care_plan_tier: 'tier-1' }] })
      return response(result)
    })
    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /H4 Eligibility and Policy Agent/i }))
    fireEvent.change(await screen.findByLabelText('Patient'), { target: { value: 'PAT-1' } })
    fireEvent.change(screen.getByLabelText('Therapy episode'), { target: { value: 'EP-1' } })
    fireEvent.change(screen.getByLabelText('Proposed action types'), { target: { value: 'schedule' } })
    fireEvent.click(screen.getByRole('button', { name: /Check eligibility/i }))
    expect(await screen.findByText('Decision: needs review')).toBeInTheDocument()
    expect(screen.getByText(/No eligibility approval was made/)).toBeInTheDocument()
    expect(screen.getByText('POLICY_REGISTRY_EMPTY')).toBeInTheDocument()
    expect(screen.getByText('Permitted actions')).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/v1/agents/h4/eligibility-check', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ patient_id: 'PAT-1', therapy_episode_id: 'EP-1', action_types: ['schedule'] }),
    }))
  })
})
