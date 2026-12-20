import { useCallback, useEffect, useRef, useState } from 'react'
import { getNotifications, getUnreadCount, markAllNotificationsRead, markNotificationRead, type AppNotification } from '../../services/notifications/notificationService'
import { approvePlan, DATA_CHANGED_EVENT, getPlan, NOTIFICATIONS_EVENT, rejectPlan, type PlanView } from '../../services/assistant/planService'
import PlanCard from '../assistant/PlanCard'
import '../assistant/PlanCard.css'
import './NotificationBell.css'

const POLL_MS = 20000

function timeAgo(iso: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  if (minutes < 1440) return `${Math.round(minutes / 60)}h ago`
  return `${Math.round(minutes / 1440)}d ago`
}

function PlanReview({ planId, onDecided }: { planId: string; onDecided: () => void }) {
  const [plan, setPlan] = useState<PlanView | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState('')

  useEffect(() => { getPlan(planId).then(setPlan).catch((e) => setError(e instanceof Error ? e.message : 'Could not load the plan.')) }, [planId])

  const decide = async (action: 'approve' | 'reject') => {
    setBusy(true); setError('')
    try {
      const result = action === 'approve' ? await approvePlan(planId) : await rejectPlan(planId, note)
      setPlan(result)
      if (action === 'approve' && result.status === 'created') window.dispatchEvent(new Event(DATA_CHANGED_EVENT))
      onDecided()
    } catch (e) { setError(e instanceof Error ? e.message : 'Something went wrong.') } finally { setBusy(false) }
  }

  if (!plan) return <p className="bell-muted">{error || 'Loading plan…'}</p>
  return (
    <PlanCard plan={plan} compact>
      {plan.can_decide && (
        <>
          <div className="plan-actions">
            <button type="button" className="primary" disabled={busy} onClick={() => void decide('approve')}>{busy && !rejecting ? 'Creating…' : 'Approve & create'}</button>
            <button type="button" className="danger" disabled={busy} onClick={() => (rejecting ? void decide('reject') : setRejecting(true))}>{rejecting ? 'Confirm reject' : 'Reject'}</button>
          </div>
          {rejecting && <textarea className="plan-reject-note" rows={2} maxLength={500} placeholder="Reason (optional)" value={note} onChange={(e) => setNote(e.target.value)} />}
        </>
      )}
      {plan.status !== 'pending_approval' && <p className="plan-note">Requested by {plan.requested_by}.</p>}
      {error && <p className="plan-note plan-error">{error}</p>}
    </PlanCard>
  )
}

export default function NotificationBell() {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<AppNotification[]>([])
  const [unread, setUnread] = useState(0)
  const [expanded, setExpanded] = useState('')
  const root = useRef<HTMLDivElement>(null)

  const refreshCount = useCallback(() => { getUnreadCount().then((r) => setUnread(r.unread)).catch(() => undefined) }, [])
  const refreshList = useCallback(() => { getNotifications().then(setItems).catch(() => undefined); refreshCount() }, [refreshCount])

  useEffect(() => {
    refreshCount()
    const timer = window.setInterval(() => (document.hidden ? undefined : open ? refreshList() : refreshCount()), POLL_MS)
    const onRefresh = () => refreshList()
    window.addEventListener(NOTIFICATIONS_EVENT, onRefresh)
    return () => { window.clearInterval(timer); window.removeEventListener(NOTIFICATIONS_EVENT, onRefresh) }
  }, [open, refreshCount, refreshList])

  useEffect(() => {
    if (!open) return
    refreshList()
    const onDown = (e: MouseEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open, refreshList])

  const toggleItem = (n: AppNotification) => {
    setExpanded(expanded === n.id ? '' : n.id)
    if (!n.is_read) {
      void markNotificationRead(n.id).then((r) => setUnread(r.unread)).catch(() => undefined)
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)))
    }
  }
  const readAll = () => { void markAllNotificationsRead().then(() => { setUnread(0); setItems((prev) => prev.map((x) => ({ ...x, is_read: true }))) }) }

  return (
    <div className="bell-root" ref={root}>
      <button className="notification-button" type="button" aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        ♧{unread > 0 && <b>{unread > 9 ? '9+' : unread}</b>}
      </button>
      {open && (
        <section className="bell-panel" role="dialog" aria-label="Notifications">
          <header><strong>Notifications</strong><button type="button" onClick={readAll} disabled={!unread}>Mark all read</button></header>
          <div className="bell-list">
            {!items.length && <p className="bell-muted bell-empty">You're all caught up.</p>}
            {items.map((n) => (
              <article key={n.id} className={`bell-item${n.is_read ? '' : ' unread'}${n.type === 'plan_approval_request' ? ' action' : ''}`}>
                <button type="button" className="bell-item-head" onClick={() => toggleItem(n)} aria-expanded={expanded === n.id}>
                  <span className="bell-dot" aria-hidden="true" />
                  <span className="bell-item-text"><strong>{n.title}</strong><span>{n.body}</span><small>{timeAgo(n.created_at)}</small></span>
                </button>
                {expanded === n.id && n.data?.plan_id && <PlanReview planId={n.data.plan_id} onDecided={refreshList} />}
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
