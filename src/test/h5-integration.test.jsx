import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'

const ok = payload => ({ ok: true, status: 200, json: async () => payload })

function coordination(status, eligibility) {
  return {
    coordination_id: 'COORD-1', status, patient_id: 'PAT-1', therapy_episode_id: 'EP-1',
    recommended_action_type: null, rationale: 'Coordinate recorded follow-up.', evidence_ids: ['EVID-1'],
    evidence_status: 'caller_supplied_unverified', existing_intervention_id: null, task_created: false,
    approval_status: 'not_requested', next_step: 'Resolve H4 eligibility or missing context before coordinating care.',
    context_status: { h3: 'available', h1: 'available', h2: 'unavailable', h6: 'available', h6_active_assignment_count: 1 },
    eligibility,
  }
}

const h4 = { decision: 'needs_review', permitted_actions: [], restricted_actions: [], escalation_required_actions: [],
  action_results: [], reason_codes: ['POLICY_REGISTRY_EMPTY'], policy_reference: null, policy_version: null }

describe('H5 Sarah coordination integration', () => {
  it('displays H4 needs_review, context availability, and unverified evidence without claiming task creation', async () => {
    const apiFetch = vi.fn(async url => {
      if (url.includes('/api/data/patients')) return ok({ rows: [{ patient_id: 'PAT-1', first_name: 'Test' }] })
      if (url.includes('/api/data/therapy_episodes')) return ok({ rows: [{ patient_id: 'PAT-1', therapy_episode_id: 'EP-1', care_plan_tier: 'tier-1' }] })
      return ok(coordination('needs_review', h4))
    })
    render(<SarahAssistant apiBase="" apiFetch={apiFetch} patients={[]} nurses={[]} h2Only />)
    fireEvent.click(screen.getByRole('button', { name: /Open Sarah AI Assistant/i }))
    fireEvent.click(screen.getByRole('button', { name: /H5 Care Coordination Agent/i }))
    fireEvent.change(await screen.findByLabelText('Patient'), { target: { value: 'PAT-1' } })
    fireEvent.change(screen.getByLabelText('Therapy episode'), { target: { value: 'EP-1' } })
    fireEvent.change(screen.getByLabelText(/Candidate action types/), { target: { value: 'schedule_follow_up' } })
    fireEvent.change(screen.getByLabelText('Coordination rationale'), { target: { value: 'Coordinate recorded follow-up.' } })
    fireEvent.change(screen.getByLabelText(/Evidence reference IDs/), { target: { value: 'EVID-1' } })
    fireEvent.click(screen.getByRole('button', { name: /Check coordination/i }))
    expect(await screen.findByText('Coordination status: needs review')).toBeInTheDocument()
    expect(screen.getByText((_, element) => element?.tagName === 'P' && element.textContent.includes('Task created: No'))).toBeInTheDocument()
    expect(screen.getByText(/caller_supplied_unverified/)).toBeInTheDocument()
    expect(screen.getByText(/H4 eligibility: needs review/i)).toBeInTheDocument()
    expect(screen.getByText(/POLICY_REGISTRY_EMPTY/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/v1/agents/h5/coordinate', expect.objectContaining({ method: 'POST' }))
  })
})
