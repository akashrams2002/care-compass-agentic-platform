import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import C2Supervisor from './C2Supervisor'

const ready = {
  request_id: 'REQ-1', route_outcome: 'READY_FOR_C2',
  handoff_token: 'signed-c1-session-bound-handoff-token',
  routing_decision: { decision_id: 'DEC-1', routing_ready: true, handoff: { ready: true }, workflow: { workflow_id: 'SCN3' } },
}

describe('C2Supervisor', () => {
  it('posts the exact C1 decision and labels mock execution', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      c2_status: 'EXECUTION_COMPLETED', execution_status: 'SUCCESS', execution_authorized: true,
      authorization_reason: 'Granted', total_groups: 1, total_agents: 1, mock_execution: true,
      aggregated_result: { group_results: [], agent_results: [{ demo: 'CARE', agent_id: 'H1', status: 'SUCCESS', mock_execution: true }] },
    }) })
    render(<C2Supervisor apiBase="" apiFetch={apiFetch} c1Result={ready}/> )
    fireEvent.click(screen.getByRole('button', { name: 'Execute C2 supervisor' }))
    expect(await screen.findByText(/MOCK EXECUTION/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/c2/execute', expect.objectContaining({ body: JSON.stringify({ routing_decision: ready.routing_decision, handoff_token: ready.handoff_token }) }))
  })

  it('disables execution until C1 is ready', () => {
    render(<C2Supervisor apiBase="" apiFetch={vi.fn()} c1Result={{ ...ready, route_outcome: 'FALLBACK' }}/> )
    expect(screen.getByRole('button', { name: 'Execute C2 supervisor' })).toBeDisabled()
  })

  it('surfaces backend handoff errors', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: false, status: 422, json: async () => ({ detail: { error: 'Rejected handoff' } }) })
    render(<C2Supervisor apiBase="" apiFetch={apiFetch} c1Result={ready}/> )
    fireEvent.click(screen.getByRole('button', { name: 'Execute C2 supervisor' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Rejected handoff')
  })
})
