import { useCallback, useState } from 'react'
import { ArrowLeft, BookOpenCheck, FileSearch, MapPinned, Route, ShieldCheck, Workflow, Activity } from 'lucide-react'
import C1Router from './C1Router'
import C2Supervisor from './C2Supervisor'
import S3Geospatial from './S3Geospatial'
import S4Resilience from './S4Resilience'
import S5Explanation from './S5Explanation'
import S6Recall from './S6Recall'

const agents = [
  { id: 'c1', name: 'C1 Router', purpose: 'Classify an operator request and prepare a validated workflow handoff for C2.', Icon: Route },
  { id: 'c2', name: 'C2 Supervisor', purpose: 'Execute a validated C1 handoff through the configured supervisor groups.', Icon: Workflow },
  { id: 's3', name: 'S3 Geospatial Exposure', purpose: 'Resolve asset locations and calculate nearby resources, routing estimates and regional exposure.', Icon: MapPinned },
  { id: 's4', name: 'S4 Component Resilience', purpose: 'Assess an existing resilience alert, its recorded dependencies, recovery state and evidence.', Icon: Activity },
  { id: 's5', name: 'S5 Explanation Agent', purpose: 'Explain a supplied care or device decision with its source evidence, confidence and limitations.', Icon: FileSearch },
  { id: 's6', name: 'S6 Recall and Knowledge Agent', purpose: 'Answer questions using PostgreSQL datasets authorized for your signed-in role.', Icon: BookOpenCheck },
]

export default function IntegratedAgentWorkspace({ apiBase, apiFetch }) {
  const [selected, setSelected] = useState('')
  const [states, setStates] = useState({ c1: 'Not yet run', c2: 'Not yet run', s3: 'Not yet run', s4: 'Not yet run', s5: 'Not yet run', s6: 'Not yet run' })
  const [c1Result, setC1Result] = useState(null)
  const setAgentState = useCallback((id, value) => setStates(current => ({ ...current, [id]: value })), [])
  const setS5State = useCallback(value => setAgentState('s5', value), [setAgentState])
  const setS6State = useCallback(value => setAgentState('s6', value), [setAgentState])
  const setC1State = useCallback(value => setAgentState('c1', value), [setAgentState])
  const setC2State = useCallback(value => setAgentState('c2', value), [setAgentState])
  const setS3State = useCallback(value => setAgentState('s3', value), [setAgentState])
  const setS4State = useCallback(value => setAgentState('s4', value), [setAgentState])
  const agent = agents.find(item => item.id === selected)

  return <section className="integrated-agent-workspace" aria-label="Integrated Agent Workspace">
    <div className="integrated-agent-intro">
      <span className="integrated-agent-kicker"><ShieldCheck size={15}/> AUTHENTICATED CARE COMPASS SERVICES</span>
      <h2>Integrated Agent Workspace</h2>
      <p>Use the integrated explanation and recall services through your existing Care Compass session. Agent state reflects actual requests from this session.</p>
    </div>
    {agent ? <>
      <button className="integrated-agent-back secondary" type="button" onClick={() => setSelected('')}><ArrowLeft size={15}/> All integrated agents</button>
      {selected === 'c1'
        ? <C1Router apiBase={apiBase} apiFetch={apiFetch} onStateChange={setC1State} onRoutingResult={setC1Result}/>
        : selected === 'c2'
          ? <C2Supervisor apiBase={apiBase} apiFetch={apiFetch} c1Result={c1Result} onStateChange={setC2State}/>
          : selected === 's3'
            ? <S3Geospatial apiBase={apiBase} apiFetch={apiFetch} onStateChange={setS3State}/>
            : selected === 's4'
              ? <S4Resilience apiBase={apiBase} apiFetch={apiFetch} onStateChange={setS4State}/>
        : selected === 's5'
          ? <S5Explanation apiBase={apiBase} apiFetch={apiFetch} onStateChange={setS5State}/>
          : <S6Recall apiBase={apiBase} apiFetch={apiFetch} onStateChange={setS6State}/>}
    </> : <div className="integrated-agent-grid">
      {agents.map(({ id, name, purpose, Icon }) => <article className="integrated-agent-card panel" key={id}>
        <div className="integrated-agent-card-icon"><Icon size={21}/></div>
        <div className="integrated-agent-card-copy"><h3>{name}</h3><p>{purpose}</p></div>
        <span className={'integrated-agent-status '+(states[id] === 'Successful' ? 'is-success' : states[id] === 'Failed' ? 'is-failed' : states[id] === 'Running' ? 'is-running' : states[id] === 'Unavailable' ? 'is-unavailable' : '')} role="status">{states[id]}</span>
        <button className="primary integrated-agent-open" type="button" onClick={() => setSelected(id)}>Open {id.toUpperCase()}</button>
      </article>)}
    </div>}
  </section>
}
