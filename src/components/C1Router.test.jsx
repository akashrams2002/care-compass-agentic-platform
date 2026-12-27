import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import C1Router from './C1Router'

describe('C1Router', () => {
  it('sends only the operator request through the authenticated API helper and reports service failure', async () => {
    const apiFetch = vi.fn().mockResolvedValue({
      ok: false, status: 503, json: async () => ({ detail: { error: 'C1 routing is temporarily unavailable.' } }),
    })
    render(<C1Router apiBase="http://backend" apiFetch={apiFetch} />)
    fireEvent.change(screen.getByLabelText('Care Compass request'), { target: { value: 'Route this device service request.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Route with C1' }))

    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(1))
    expect(apiFetch.mock.calls[0][0]).toBe('http://backend/api/c1/route')
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({ user_input: 'Route this device service request.' })
    await screen.findByRole('alert')
    expect(screen.getByRole('alert')).toHaveTextContent('C1 routing is temporarily unavailable.')
  })
})
