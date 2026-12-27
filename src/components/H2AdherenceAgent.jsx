import { useEffect, useState } from 'react'
import { AlertTriangle, Pill, ShieldCheck } from 'lucide-react'
import { h2ResponseError, validateH2Availability } from '../utils/h2Adherence'

export default function H2AdherenceAgent({ apiBase, apiFetch }) {
  const [availability, setAvailability] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    async function loadAvailability() {
      setLoading(true)
      setError('')
      try {
        const response = await apiFetch(`${apiBase}/api/sarah/copilot/adherence/status`)
        let payload
        try { payload = await response.json() }
        catch { throw new Error(`Sarah returned invalid H2 status JSON (HTTP ${response.status}).`) }
        if (!response.ok) throw new Error(h2ResponseError(payload, `H2 status unavailable (HTTP ${response.status}).`))
        if (active) setAvailability(validateH2Availability(payload))
      } catch (requestError) {
        if (active) setError(requestError.message || 'H2 availability could not be verified.')
      } finally {
        if (active) setLoading(false)
      }
    }
    loadAvailability()
    return () => { active = false }
  }, [apiBase, apiFetch])

  return <section className="h2-adherence" aria-label="H2 Adherence Agent">
    <div className="h2-adherence-intro">
      <span className="h2-adherence-kicker"><Pill size={14}/> H2 · ADHERENCE AGENT</span>
      <h2>Medication-taking adherence</h2>
      <p>H2 can only report on verified medication orders and medication-taking evidence. It does not infer that a medicine was taken from a prescription, supply record, or missing event.</p>
    </div>
    {loading && <p className="h2-adherence-loading" role="status">Checking H2 evidence-source availability…</p>}
    {error && <p className="h2-adherence-error" role="alert">{error}</p>}
    {availability && <div className="h2-adherence-unavailable" role="status">
      <h3><AlertTriangle size={17}/> Assessment unavailable</h3>
      <p>{availability.message}</p>
      <p>No adherence conclusion was made. Missing records are not interpreted as non-adherence.</p>
    </div>}
    <p className="h2-adherence-safety"><ShieldCheck size={15}/> Human clinical review is required. H2 has no medication evidence source or approved assessment rules configured.</p>
  </section>
}
