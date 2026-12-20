import { useState } from 'react'
import type { PlanView } from '../../services/assistant/planService'
import './PlanCard.css'

const STATUS_LABEL: Record<string, string> = {
  pending_approval: 'Awaiting approval', creating: 'Creating…', created: 'Created', rejected: 'Rejected', failed: 'Failed', undone: 'Undone',
}

export default function PlanCard({ plan, compact = false, children }: { plan: PlanView; compact?: boolean; children?: React.ReactNode }) {
  const [open, setOpen] = useState(!compact)
  const s = plan.summary
  return (
    <div className={`plan-card status-${plan.status}`}>
      <div className="plan-card-head">
        <strong>{plan.title}</strong>
        <span className="plan-chip">{STATUS_LABEL[plan.status] ?? plan.status}</span>
      </div>
      <div className="plan-stats">
        <span><b>{s.epics}</b> epics</span><span><b>{s.stories}</b> stories</span>
        <span><b>{s.tasks}</b> tasks</span><span><b>{s.sprints}</b> sprints</span>
        <span><b>{s.total_story_points}</b> pts</span>
      </div>
      {plan.status === 'pending_approval' && !plan.can_decide && <p className="plan-note">A Project Manager or Admin has been asked to approve this. Nothing is created until they do.</p>}
      {plan.decision_note && <p className="plan-note">Reason: {plan.decision_note}</p>}
      {plan.error && <p className="plan-note plan-error">{plan.error}</p>}
      <button type="button" className="plan-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Hide details' : 'Show details'}</button>
      {open && (
        <div className="plan-details">
          <ul className="plan-sprints">
            {s.sprints_overview.map((sp) => <li key={sp.name}><b>{sp.name}</b> <small>{sp.start_date} → {sp.end_date}</small> · {sp.stories} stories, {sp.points} pts</li>)}
          </ul>
          {s.outline.map((e) => (
            <div key={e.epic} className="plan-epic">
              <h5>{e.epic}</h5>
              <ul>{e.stories.map((st) => <li key={st.title}>{st.title} <small>· {st.points} pts · {st.tasks} tasks · {st.sprint}</small></li>)}</ul>
            </div>
          ))}
          {s.warnings.map((w) => <p key={w} className="plan-note">⚠ {w}</p>)}
        </div>
      )}
      {children}
    </div>
  )
}
