import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import S4Resilience from './S4Resilience'

const response = {
  agent_id: 'S4', request_id: 'REQ-1', processing_status: 'PARTIAL_SUCCESS',
  disruption: { disruption_id: 'ALT-1', event_type: 'facility_outage', description: 'Recorded outage', additional_data: { synthetic_record: false } },
  impact_assessment: {
    impact_summary: 'One hospital and one shipment have recorded location dependencies.',
    impacted_hospitals: [{ entity_id: 'H-1', entity_type: 'hospital', impact_description: 'Location matched', source_id: 'H-1', source_system: 'Care Compass PostgreSQL' }],
    impacted_shipments: [{ entity_id: 'SH-1', entity_type: 'shipment', impact_description: 'Endpoint matched' }],
    impacted_patients: [],
  },
  recovery_record: { disruption_id: 'ALT-1', response_status: null, recovery_status: null, updates: [] },
  evidence: [{ evidence_id: 'EV-1', evidence_type: 'resilience_alert_record', entity_id: 'ALT-1', source_system: 'Care Compass PostgreSQL', reference: 'public.resilience_alerts/ALT-1' }],
  warnings: ['No S4 recovery table; no recovery progress was inferred.'],
}

describe('S4Resilience', () => {
  it('posts an existing alert ID and renders actual workflow, impact, evidence and recovery warnings', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      source_data_classification: 'OPERATIONAL_RECORD', source_record: { source_system: 'Care Compass PostgreSQL', table: 'resilience_alerts', record_id: 'ALT-1' },
      workflow_stages: ['Disruption Ingestion', 'Alert Correlation', 'Dependency Resolution', 'Impact Assessment', 'Recovery Tracking', 'Evidence Validation', 'Response Construction'],
      response,
    }) })
    render(<S4Resilience apiBase="" apiFetch={apiFetch}/> )
    fireEvent.change(screen.getByLabelText('Existing resilience alert ID'), { target: { value: 'ALT-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run S4 resilience assessment' }))
    expect(await screen.findByText('OPERATIONAL_RECORD')).toBeInTheDocument()
    expect(screen.getByText('H-1')).toBeInTheDocument()
    expect(screen.getByText(/resilience_alert_record/)).toBeInTheDocument()
    expect(screen.getByText(/no recovery progress was inferred/i)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/s4/assess', expect.objectContaining({ body: JSON.stringify({ alert_id: 'ALT-1' }) }))
  })

  it('requires alert context and displays API errors', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: false, status: 403, json: async () => ({ detail: { error: 'Role denied' } }) })
    render(<S4Resilience apiBase="" apiFetch={apiFetch}/> )
    const submit = screen.getByRole('button', { name: 'Run S4 resilience assessment' })
    expect(submit).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Existing resilience alert ID'), { target: { value: 'ALT-1' } })
    fireEvent.click(submit)
    expect(await screen.findByRole('alert')).toHaveTextContent('Role denied')
  })
})
