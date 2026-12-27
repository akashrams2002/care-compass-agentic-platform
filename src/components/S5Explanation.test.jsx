import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import S5Explanation from './S5Explanation'

const response = (body, status = 200) => ({ ok: status < 400, status, json: async () => body })

function completeForm() {
  fireEvent.change(screen.getByLabelText('Source agent ID'), { target: { value: 'H1' } })
  fireEvent.change(screen.getByLabelText('Source agent name'), { target: { value: 'Patient Risk Agent' } })
  fireEvent.change(screen.getByLabelText('Decision label'), { target: { value: 'Recorded risk classification' } })
  fireEvent.change(screen.getByLabelText('Decision value'), { target: { value: 'HIGH' } })
}

describe('S5Explanation', () => {
  it('submits the complete contract without a frontend role and renders returned evidence and provenance', async () => {
    const evidence = [{ evidence_id: 'EV-1', source_id: 'risk-register/R-1', source_type: 'clinical_record', metadata: { provenance: { source: 'upstream' } } }]
    const apiFetch = vi.fn().mockResolvedValue(response({
      request_id: 'REQ-1',
      source_request: { confidence: { score: 0.82, level: 'HIGH' }, warnings: ['Upstream warning'], evidence },
      explanation: {
        explanation_status: 'SUCCESS',
        decision_explanation: { title: 'Decision explanation', summary: 'The returned decision has a supported source reference.', contributing_factors: [{ factor_id: 'F-1', explanation: 'Recorded factor.', evidence_ids: ['EV-1'] }] },
        evidence_references: [{ evidence_id: 'EV-1', source_id: 'risk-register/R-1' }],
        limitations: [], validation: { evidence_reference_status: 'VALID', factor_mapping_status: 'VALID', unsupported_claims: [] },
        metadata: { confidence_score: 0.82, semantic_support_verified: false },
      },
    }))
    render(<S5Explanation apiBase="/api" apiFetch={apiFetch} />)
    completeForm()
    fireEvent.change(screen.getByLabelText('Evidence records and references (JSON array)'), { target: { value: JSON.stringify(evidence) } })
    fireEvent.change(screen.getByLabelText('Upstream confidence (JSON object, optional)'), { target: { value: '{"score":0.82,"level":"HIGH"}' } })
    fireEvent.change(screen.getByLabelText('Warnings (one per line)'), { target: { value: 'Upstream warning' } })
    fireEvent.click(screen.getByRole('button', { name: 'Submit to S5' }))
    await screen.findByRole('heading', { name: 'Decision explanation' })

    const [url, options] = apiFetch.mock.calls[0]
    expect(url).toBe('/api/api/s5/explanations')
    const sent = JSON.parse(options.body)
    expect(sent.user_context).toEqual({})
    expect(sent).not.toHaveProperty('user_id')
    expect(sent).not.toHaveProperty('user_role')
    expect(sent.evidence).toEqual(evidence)
    expect(screen.getAllByText(/risk-register\/R-1/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Semantic support verified: No/)).toBeInTheDocument()
    expect(screen.getAllByText('Upstream warning').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/provenance/).length).toBeGreaterThanOrEqual(1)
  })

  it('renders backend validation and authorization errors', async () => {
    const apiFetch = vi.fn().mockResolvedValue(response({ detail: { error: 'Invalid ExplanationRequest.' } }, 422))
    render(<S5Explanation apiBase="/api" apiFetch={apiFetch} />)
    completeForm()
    fireEvent.click(screen.getByRole('button', { name: 'Submit to S5' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Invalid ExplanationRequest.'))
  })
})
