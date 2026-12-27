import { useState } from 'react'
import { MapPinned, Search } from 'lucide-react'

async function readBody(response) { try { return await response.json() } catch { return {} } }
function errorMessage(body, fallback) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || JSON.stringify(detail)
  return body?.error || body?.message || fallback
}

export default function S3Geospatial({ apiBase, apiFetch, onStateChange = () => {} }) {
  const [deviceId, setDeviceId] = useState('')
  const [hospitalId, setHospitalId] = useState('')
  const [caseId, setCaseId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (busy || (!deviceId.trim() && !hospitalId.trim())) return
    const body = {}
    if (deviceId.trim()) body.device_id = deviceId.trim()
    if (hospitalId.trim()) body.hospital_id = hospitalId.trim()
    if (caseId.trim()) body.case_id = caseId.trim()
    setBusy(true); setError(''); setResult(null); onStateChange('Running')
    try {
      const response = await apiFetch(`${apiBase}/api/s3/geospatial-context`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      const payload = await readBody(response)
      if (!response.ok) throw new Error(errorMessage(payload, `S3 request failed (HTTP ${response.status}).`))
      setResult(payload)
      onStateChange(payload.status === 'COMPLETE' ? 'Successful' : payload.status || 'Complete')
    } catch (err) {
      setError(err.message || 'S3 could not resolve geospatial context.')
      onStateChange(err instanceof TypeError ? 'Unavailable' : 'Failed')
    } finally { setBusy(false) }
  }
  const geo = result?.geo_context
  const location = geo?.asset_location
  const exposure = geo?.exposure
  return <section className="integrated-agent-detail" aria-label="S3 Geospatial Exposure Agent">
    <div className="integrated-agent-detail-head">
      <div className="integrated-agent-card-icon"><MapPinned size={20}/></div>
      <div><h2>S3 Geospatial Exposure Agent</h2><p>Resolve a device or hospital from Care Compass records and calculate deterministic geographic context.</p></div>
      <span className={'integrated-agent-status '+(busy ? 'is-running' : result?.status === 'COMPLETE' ? 'is-success' : error ? 'is-failed' : '')} role="status">{busy ? 'Running' : result?.status || (error ? 'Failed' : 'Not yet run')}</span>
    </div>
    <form className="s6-recall-form" onSubmit={submit}>
      <label className="s6-query-label">Device ID (optional)<input maxLength={64} value={deviceId} onChange={event => setDeviceId(event.target.value)} placeholder="Care Compass device ID"/></label>
      <label className="s6-query-label">Hospital ID (optional)<input maxLength={64} value={hospitalId} onChange={event => setHospitalId(event.target.value)} placeholder="Care Compass hospital ID"/></label>
      <label className="s6-query-label">Case ID (optional)<input maxLength={64} value={caseId} onChange={event => setCaseId(event.target.value)} placeholder="Audit context"/></label>
      <p>Enter a device ID or hospital ID. Coordinates are loaded from the authenticated Care Compass backend; the browser cannot supply them.</p>
      {error && <p className="integrated-agent-error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={busy || (!deviceId.trim() && !hospitalId.trim())}><Search size={15}/>{busy ? 'Resolving location…' : 'Run S3 geospatial analysis'}</button>
    </form>
    {result && <section className="integrated-agent-result" aria-label="S3 geospatial result">
      <div className="integrated-agent-result-head"><div><span className="integrated-agent-kicker">GEOSPATIAL CONTEXT</span><h3>{location?.entity_id || 'Location unavailable'}</h3></div><span className="tag teal">{result.status}</span></div>
      <p>Routing: {result.routing_status} · Provider: {result.routing_provider || 'Not supplied'}{result.is_synthetic ? ' · SYNTHETIC FALLBACK' : ''}</p>
      <p>Location source: {location?.resolution_level || 'Not resolved'}{location?.region ? ` · ${location.region}` : ''}{location?.city ? ` · ${location.city}` : ''}</p>
      {location?.latitude != null && location?.longitude != null && <p>Resolved coordinates: {location.latitude}, {location.longitude}</p>}
      <div className="integrated-result-columns">
        <section><h4>Nearest candidate</h4><p>Distance: {geo?.distance_km ?? 'Unavailable'} km</p><p>ETA: {geo?.eta_min ?? 'Unavailable'} min</p></section>
        <section><h4>Regional exposure</h4><p>Level: {exposure?.level || 'Not returned'}</p><p>{exposure?.impact_summary || 'No exposure summary returned.'}</p>{exposure?.active_alert_ids?.length > 0 && <p>Alerts: {exposure.active_alert_ids.join(', ')}</p>}</section>
      </div>
      <section><h4>Nearby resources</h4>{geo?.candidate_resources?.length ? <ul>{geo.candidate_resources.map((item, index) => <li key={item.resource_id || index}><b>{item.name}</b> · {item.resource_type} · {item.distance_km} km · {item.eta_min} min · {item.routing_provider}{item.is_synthetic && ' (synthetic route estimate)'}</li>)}</ul> : <p>No nearby resources were returned.</p>}</section>
      {(geo?.data_quality_flags || []).length > 0 && <section><h4>Data quality</h4><ul>{geo.data_quality_flags.map((flag, index) => <li key={index}>{flag}</li>)}</ul></section>}
    </section>}
  </section>
}
