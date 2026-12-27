import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import SarahAssistant from '../components/SarahAssistant'

const response = {
  ok: true,
  status: 200,
  headers: { get: () => 'application/json' },
  json: async () => ({
    ranked_candidates: [{
      nurse_id: 'N-2', nurse_name: 'Assigned Candidate', specialty: 'Cardiology', shift: 'Day',
      score: 55, reasons: ['specialty match'], patient_context_flags: [], remaining_capacity: 1,
      current_load: 0, capacity: 1, is_current_assignment: false,
    }],
    excluded_candidates: [], limitations: [],
  }),
}

describe('H6 approver identity', () => {
  it('uses the authenticated app profile for approval and rejection labels', async () => {
    const apiFetch = vi.fn().mockResolvedValue(response)
    render(<SarahAssistant
      apiBase="/api"
      apiFetch={apiFetch}
      patients={[{ id: 'P-1', name: 'Test Patient' }]}
      nurses={[{ id: 'N-2', specialty: 'Cardiology' }]}
      onRefresh={vi.fn()}
      approverName="Emily Carter"
    />)

    fireEvent.click(screen.getByRole('button', { name: 'Open Sarah AI Assistant' }))
    fireEvent.click(screen.getByRole('button', { name: /H6 Nurse Assignment Agent/ }))
    fireEvent.change(screen.getByLabelText('Patient'), { target: { value: 'P-1' } })

    expect(await screen.findByRole('button', { name: 'Emily Carter: approve' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Emily Carter: reject' })).toBeInTheDocument()
    expect(screen.getByText(/Emily Carter must approve every assignment change/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith(expect.stringContaining('/api/h6/recommendations?'))
  })
})
