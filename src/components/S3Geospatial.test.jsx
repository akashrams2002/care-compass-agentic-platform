import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import S3Geospatial from './S3Geospatial'

describe('S3Geospatial', () => {
  it('posts only supplied Care Compass identifiers and renders backend provenance and quality data', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      status: 'COMPLETE', routing_status: 'FALLBACK', routing_provider: 'controlled_mock_gis', is_synthetic: true,
      geo_context: {
        distance_km: 8.2, eta_min: 14.1,
        asset_location: { entity_id: 'D-1', resolution_level: 'hospital_fallback', region: 'AZ-South', latitude: 32.2, longitude: -110.9 },
        exposure: { level: 'HIGH', impact_summary: 'Alert near asset', active_alert_ids: ['A-1'] },
        candidate_resources: [{ resource_id: 'T-1', name: 'Tech One', resource_type: 'technician', distance_km: 8.2, eta_min: 14.1, routing_provider: 'controlled_mock_gis', is_synthetic: true }],
        data_quality_flags: ['Device coordinates missing; checking hospital.'],
      },
    }) })
    render(<S3Geospatial apiBase="" apiFetch={apiFetch}/> )
    fireEvent.change(screen.getByLabelText('Device ID (optional)'), { target: { value: 'D-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run S3 geospatial analysis' }))
    expect(await screen.findByText(/SYNTHETIC FALLBACK/)).toBeInTheDocument()
    expect(screen.getByText(/Tech One/)).toBeInTheDocument()
    expect(screen.getByText(/Device coordinates missing/)).toBeInTheDocument()
    expect(apiFetch).toHaveBeenCalledWith('/api/s3/geospatial-context', expect.objectContaining({ body: JSON.stringify({ device_id: 'D-1' }) }))
  })

  it('requires location context and shows backend errors', async () => {
    const apiFetch = vi.fn().mockResolvedValue({ ok: false, status: 503, json: async () => ({ detail: { error: 'Geospatial service unavailable' } }) })
    render(<S3Geospatial apiBase="" apiFetch={apiFetch}/> )
    const submit = screen.getByRole('button', { name: 'Run S3 geospatial analysis' })
    expect(submit).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Hospital ID (optional)'), { target: { value: 'H-1' } })
    fireEvent.click(submit)
    expect(await screen.findByRole('alert')).toHaveTextContent('Geospatial service unavailable')
  })
})
