import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import IntegratedAgentWorkspace from './IntegratedAgentWorkspace'
import SarahAssistant from './SarahAssistant'

describe('IntegratedAgentWorkspace', () => {
  it('shows C1, C2, S3, S4, S5 and S6 with honest initial state and opens the selected agent', () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ scopes: ['devices'] }) })
    render(<IntegratedAgentWorkspace apiBase="/api" apiFetch={apiFetch} />)
    expect(screen.getByText('C1 Router')).toBeInTheDocument()
    expect(screen.getByText('C2 Supervisor')).toBeInTheDocument()
    expect(screen.getByText('S3 Geospatial Exposure')).toBeInTheDocument()
    expect(screen.getByText('S4 Component Resilience')).toBeInTheDocument()
    expect(screen.getByText('S5 Explanation Agent')).toBeInTheDocument()
    expect(screen.getByText('S6 Recall and Knowledge Agent')).toBeInTheDocument()
    expect(screen.getAllByText('Not yet run')).toHaveLength(6)
    fireEvent.click(screen.getByRole('button', { name: 'Open C1' }))
    expect(screen.getByRole('heading', { name: 'C1 Router' })).toBeInTheDocument()
  })

  it('continues to open S5 after adding C1', () => {
    const apiFetch = vi.fn()
    render(<IntegratedAgentWorkspace apiBase="/api" apiFetch={apiFetch} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open S5' }))
    expect(screen.getByRole('heading', { name: 'S5 Explanation Agent' })).toBeInTheDocument()
  })
})

describe('Sarah Assistant compatibility', () => {
  it('preserves the six existing agent options and labels', () => {
    render(<SarahAssistant apiBase="/api" apiFetch={vi.fn()} patients={[]} nurses={[]} onRefresh={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Open Sarah AI Assistant' }))
    for (const name of [
      'H6 Nurse Assignment Agent', 'Patient Care Agent', 'Clinical Alert Agent',
      'Care Planning Agent', 'Handover Agent', 'Operations Copilot',
    ]) expect(screen.getByText(name)).toBeInTheDocument()
  })
})
