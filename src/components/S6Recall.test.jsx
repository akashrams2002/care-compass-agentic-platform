import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import S6Recall from './S6Recall'

const response = (body, status = 200) => ({ ok: status < 400, status, json: async () => body })
const scopes = ['device_alarms', 'devices', 'facilities', 'my_care', 'patient_alerts', 'therapy']

describe('S6Recall', () => {
  it('loads authenticated scopes, submits only selected scope and renders returned evidence and memory limitation', async () => {
    const apiFetch = vi.fn()
      .mockResolvedValueOnce(response({ scopes }))
      .mockResolvedValueOnce(response({ s6_response: {
        response_type: 'operational_question', response_status: 'success', answer: 'One authorized device record was returned.',
        key_facts: ['Device DEV-1 is active.'], operational_status: 'active', identified_risks: ['Needs review'], recommendations: ['Review the source record.'],
        evidence_sources: [{ source_id: 'care-compass:devices:DEV-1', source_name: 'Care Compass PostgreSQL dataset: devices', record_id: 'DEV-1', reference: 'devices/DEV-1' }],
        limitations: ['Case/workflow memory is unavailable because no real C4 integration is configured.'],
      } }))
    render(<S6Recall apiBase="/api" apiFetch={apiFetch} />)
    const deviceScope = await screen.findByRole('checkbox', { name: /devices/ })
    fireEvent.click(deviceScope)
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'What is the device status?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask S6' }))
    await screen.findByText('One authorized device record was returned.')

    expect(apiFetch.mock.calls[0][0]).toBe('/api/api/s6/scopes')
    expect(apiFetch.mock.calls[1][0]).toBe('/api/api/s6/recall')
    expect(JSON.parse(apiFetch.mock.calls[1][1].body)).toEqual({ user_query: 'What is the device status?', requested_scope: ['devices'] })
    expect(screen.getByText('care-compass:devices:DEV-1')).toBeInTheDocument()
    expect(screen.getByText(/Case\/workflow memory is unavailable/)).toBeInTheDocument()
    expect(screen.getByText('Needs review')).toBeInTheDocument()
  })

  it('shows loading while permitted scopes are loading', () => {
    const apiFetch = vi.fn(() => new Promise(() => {}))
    render(<S6Recall apiBase="/api" apiFetch={apiFetch} />)
    expect(screen.getByText('Loading datasets permitted for this session…')).toBeInTheDocument()
    expect(screen.getAllByRole('status')[0]).toHaveTextContent('Running')
  })

  it('accurately displays empty retrieval and memory-unavailable disclosure', async () => {
    const apiFetch = vi.fn()
      .mockResolvedValueOnce(response({ scopes: ['devices'] }))
      .mockResolvedValueOnce(response({ s6_response: { response_type: 'operational_question', response_status: 'insufficient_data', answer: 'Insufficient authorized operational information.', key_facts: [], identified_risks: [], recommendations: [], evidence_sources: [], limitations: ['Case/workflow memory unavailable.'] } }))
    render(<S6Recall apiBase="/api" apiFetch={apiFetch} />)
    fireEvent.click(await screen.findByRole('checkbox', { name: /devices/ }))
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Find a device' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask S6' }))
    await screen.findByText('Insufficient authorized operational information.')
    expect(screen.getByText('No authorized records or evidence citations were returned.')).toBeInTheDocument()
    expect(screen.getByText('Case/workflow memory unavailable.')).toBeInTheDocument()
  })

  it('displays server authorization failures instead of sending wider scopes', async () => {
    const apiFetch = vi.fn()
      .mockResolvedValueOnce(response({ scopes: ['my_care'] }))
      .mockResolvedValueOnce(response({ detail: { error: 'Requested dataset scope is not authorized.' } }, 403))
    render(<S6Recall apiBase="/api" apiFetch={apiFetch} />)
    fireEvent.click(await screen.findByRole('checkbox', { name: /my care/ }))
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Find my patients' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask S6' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Requested dataset scope is not authorized.'))
    expect(JSON.parse(apiFetch.mock.calls[1][1].body).requested_scope).toEqual(['my_care'])
  })

  it('shows unavailable when the authenticated scope service denies access', async () => {
    const apiFetch = vi.fn().mockResolvedValue(response({ detail: { error: 'No S6 datasets are authorized for this account.' } }, 403))
    render(<S6Recall apiBase="/api" apiFetch={apiFetch} />)
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Unavailable'))
    expect(screen.getByRole('alert')).toHaveTextContent('No S6 datasets are authorized for this account.')
  })
})
