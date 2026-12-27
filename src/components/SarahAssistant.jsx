import { useState } from 'react'
import { ArrowLeft, Bot, X } from 'lucide-react'
import H6NurseAgent from './H6NurseAgent'
import SarahAgentWorkspace from './SarahAgentWorkspace'
import H1PatientCareAgent from './H1PatientCareAgent'
import H2AdherenceAgent from './H2AdherenceAgent'
import H3CarePlanningAgent from './H3CarePlanningAgent'
import H4EligibilityAgent from './H4EligibilityAgent'
import H5CareCoordinationAgent from './H5CareCoordinationAgent'
import '../styles/h1-patient-care.css'
import '../styles/h2-adherence.css'
import '../styles/h3-care-planning.css'
import '../styles/h4-eligibility.css'
import '../styles/h5-care-coordination.css'
import sarahRobot from '../assets/sarah_robot.png'

const agents = [
  { id: 'h6', code: 'H6_NURSE_ASSIGNMENT', label: 'H6 Nurse Assignment Agent', active: true },
  { id: 'patient-care', code: 'PATIENT_CARE', label: 'Patient Care Agent', active: true },
  { id: 'h2-adherence', code: 'H2_ADHERENCE', label: 'H2 Adherence Agent', active: true, statusLabel: 'Evidence source unavailable' },
  { id: 'h3-care-planning', code: 'H3_CARE_PLANNING', label: 'H3 Care Planning Agent', active: true, statusLabel: 'Patient care plans' },
  { id: 'h4-eligibility', code: 'H4_ELIGIBILITY', label: 'H4 Eligibility and Policy Agent', active: true, statusLabel: 'Approved policy rules only' },
  { id: 'h5-care-coordination', code: 'H5_CARE_COORDINATION', label: 'H5 Care Coordination Agent', active: true, statusLabel: 'Coordination proposals · approval required' },
  { id: 'clinical-alert', code: 'CLINICAL_ALERT', label: 'Clinical Alert Agent', active: true },
  { id: 'care-planning', code: 'CARE_PLANNING', label: 'Care Planning Agent', active: true },
  { id: 'handover', code: 'HANDOVER', label: 'Handover Agent', active: true },
  { id: 'operations-copilot', code: 'OPERATIONS_COPILOT', label: 'Operations Copilot', active: true },
]
const LIMITED_AGENT_IDS = ['h2-adherence', 'h3-care-planning', 'h4-eligibility', 'h5-care-coordination']

export default function SarahAssistant({ apiBase, apiFetch, patients, nurses, onRefresh, approverName, h2Only = false }) {
  const [open, setOpen] = useState(false)
  const [selectedAgent, setSelectedAgent] = useState('')

  function closePanel() { setOpen(false); setSelectedAgent('') }
  const visibleAgents = h2Only ? agents.filter(agent => LIMITED_AGENT_IDS.includes(agent.id)) : agents
  const selected = visibleAgents.find(agent => agent.id === selectedAgent)

  return <>
    {open && <section className="sarah-assistant-panel" id="sarah-assistant-dialog" role="dialog" aria-modal="false" aria-labelledby="sarah-assistant-title">
      <header className="sarah-assistant-header">
        {selectedAgent
          ? <button className="sarah-assistant-back" onClick={() => setSelectedAgent('')} aria-label="Back to Sarah agents"><ArrowLeft size={18}/></button>
          : <span className="sarah-assistant-header-icon"><Bot size={19}/></span>}
        <div className="sarah-assistant-heading">
          <strong id="sarah-assistant-title">Sarah AI Assistant</strong>
          <small>{selected?.label || 'Care Compass Nursing Assistant'}</small>
        </div>
        <button className="sarah-assistant-close" onClick={closePanel} aria-label="Close Sarah AI Assistant"><X size={19}/></button>
      </header>
      <div className="sarah-assistant-content">
        {!selectedAgent ? <>
          <p className="sarah-assistant-greeting">{h2Only ? 'Select an authorized patient-care agent: H2 availability, H3 care plans, H4 eligibility, or H5 coordination.' : 'Hi Emily! How can I help you today?'}</p>
          <div className="sarah-assistant-options">
            {visibleAgents.map(agent => <button key={agent.id} className="sarah-assistant-option" onClick={() => setSelectedAgent(agent.id)}>
              <span>{agent.label}</span><small>{agent.statusLabel || (agent.active ? 'Available' : 'Coming Soon')}</small>
            </button>)}
          </div>
        </> : selectedAgent === 'h6'
          ? <H6NurseAgent apiBase={apiBase} apiFetch={apiFetch} patients={patients} nurses={nurses} onRefresh={onRefresh} approverName={approverName}/>
          : selectedAgent === 'patient-care'
            ? <H1PatientCareAgent apiBase={apiBase} apiFetch={apiFetch}/>
            : selectedAgent === 'h2-adherence'
              ? <H2AdherenceAgent apiBase={apiBase} apiFetch={apiFetch}/>
              : selectedAgent === 'h3-care-planning'
                ? <H3CarePlanningAgent apiBase={apiBase} apiFetch={apiFetch}/>
                : selectedAgent === 'h4-eligibility'
                  ? <H4EligibilityAgent apiBase={apiBase} apiFetch={apiFetch}/>
                  : selectedAgent === 'h5-care-coordination'
                    ? <H5CareCoordinationAgent apiBase={apiBase} apiFetch={apiFetch}/>
            : <SarahAgentWorkspace agent={selected} apiBase={apiBase} apiFetch={apiFetch}/>}
      </div>
    </section>}
    <button className={'sarah-assistant-launcher'+(open?' is-open':'')} onClick={() => open ? closePanel() : setOpen(true)} aria-label={open ? 'Close Sarah AI Assistant' : 'Open Sarah AI Assistant'} aria-expanded={open} aria-controls="sarah-assistant-dialog" title="Sarah AI Assistant">
      <img src={sarahRobot} alt="Sarah, AI nursing assistant"/>
    </button>
  </>
}
