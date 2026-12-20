import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { askApril, type ChatMessage } from '../../services/assistant/assistantService'
import { DATA_CHANGED_EVENT, NOTIFICATIONS_EVENT, undoPlan, type PlanView } from '../../services/assistant/planService'
import PlanCard from './PlanCard'
import './AprilAssistant.css'

const STORAGE_KEY = 'april_chat_v1'
const SUGGESTIONS = ['What projects do I have?', 'Summarize my active sprint', 'Which tasks are due soon?', 'Explain my latest user story']
const FOCUS_SUGGESTIONS = ['Summarize this project', 'How is the current sprint going?', 'Which tasks are still open?', 'List the epics and their goals']
const GREETING: ChatMessage = { id: 'hello', role: 'assistant', content: "Hi, I'm **April** ✨ your Agile Bot assistant. Ask me about your projects, sprints, user stories or tasks." }

function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong>
      : part.startsWith('`') && part.endsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : <Fragment key={i}>{part}</Fragment>)
}

// tiny safe markdown: headings, bullets, bold, code, paragraphs (no innerHTML)
function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let list: string[] = []
  const flush = () => { if (list.length) { blocks.push(<ul key={`l${blocks.length}`}>{list.map((li, i) => <li key={i}>{inline(li)}</li>)}</ul>); list = [] } }
  text.split('\n').forEach((raw) => {
    const line = raw.trim()
    const bullet = line.match(/^[*-]\s+(.*)/)
    if (bullet) { list.push(bullet[1]); return }
    flush()
    if (!line) return
    const heading = line.match(/^#{1,6}\s+(.*)/)
    blocks.push(heading ? <h4 key={blocks.length}>{inline(heading[1])}</h4> : <p key={blocks.length}>{inline(line)}</p>)
  })
  flush()
  return <>{blocks}</>
}

function loadMessages(): ChatMessage[] {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '[]') as ChatMessage[]
    return saved.length ? saved : [GREETING]
  } catch { return [GREETING] }
}

export default function AprilAssistant({ project }: { project?: { id: string; name: string } | null }) {
  const [open, setOpen] = useState(false)
  // user can dismiss the focus chip; it re-arms when they switch to a different project
  const [dismissedId, setDismissedId] = useState('')
  const [seenProjectId, setSeenProjectId] = useState(project?.id ?? '')
  if ((project?.id ?? '') !== seenProjectId) { setSeenProjectId(project?.id ?? ''); setDismissedId('') }  // re-arm on project change
  const focus = project && project.id !== dismissedId ? project : null
  const projectId = focus?.id
  const [messages, setMessages] = useState<ChatMessage[]>(loadMessages)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages.slice(-40))) }, [messages])
  useEffect(() => { if (open) { endRef.current?.scrollIntoView({ behavior: 'smooth' }); inputRef.current?.focus() } }, [open, messages, busy])
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const send = async (text: string) => {
    const message = text.trim()
    if (!message || busy) return
    const history = messages.filter((m) => m.id !== 'hello')
    setMessages((prev) => [...prev, { id: crypto.randomUUID(), role: 'user', content: message }])
    setInput('')
    setBusy(true)
    try {
      const { reply, sources, plan } = await askApril(message, history, projectId)
      setMessages((prev) => [...prev, { id: crypto.randomUUID(), role: 'assistant', content: reply, sources, plan }])
      if (plan) {
        window.dispatchEvent(new Event(NOTIFICATIONS_EVENT))
        if (plan.status === 'created') window.dispatchEvent(new Event(DATA_CHANGED_EVENT))
      }
    } catch (error) {
      setMessages((prev) => [...prev, { id: crypto.randomUUID(), role: 'assistant', content: error instanceof Error ? error.message : 'Something went wrong.', error: true }])
    } finally { setBusy(false) }
  }

  const onSubmit = (e: FormEvent) => { e.preventDefault(); void send(input) }
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input) } }
  const [undoing, setUndoing] = useState('')
  const undo = async (messageId: string, plan: PlanView) => {
    setUndoing(plan.id)
    try {
      const updated = await undoPlan(plan.id)
      setMessages((prev) => prev.map((m) => (m.id === messageId ? { ...m, plan: updated } : m)))
      window.dispatchEvent(new Event(DATA_CHANGED_EVENT))
    } catch (error) {
      setMessages((prev) => [...prev, { id: crypto.randomUUID(), role: 'assistant', content: error instanceof Error ? error.message : 'Could not undo the plan.', error: true }])
    } finally { setUndoing('') }
  }
  const reset = () => { setMessages([GREETING]); sessionStorage.removeItem(STORAGE_KEY) }

  return (
    <div className="april-root">
      {open && (
        <section className="april-panel" role="dialog" aria-label="April AI assistant">
          <header className="april-header">
            <div className="april-avatar" aria-hidden="true">A</div>
            <div className="april-title"><strong>April</strong><span><i /> AI assistant</span></div>
            <button type="button" className="april-icon-btn" onClick={reset} title="Clear chat" aria-label="Clear chat">↺</button>
            <button type="button" className="april-icon-btn" onClick={() => setOpen(false)} title="Collapse" aria-label="Collapse assistant">–</button>
          </header>

          {focus && (
            <div className="april-focus" title={focus.name}>
              <span>Focused on <b>{focus.name}</b></span>
              <button type="button" onClick={() => setDismissedId(focus.id)} aria-label="Stop focusing on this project">×</button>
            </div>
          )}

          <div className="april-messages" aria-live="polite">
            {messages.map((m) => (
              <div key={m.id} className={`april-msg ${m.role}${m.error ? ' error' : ''}`}>
                <div className="april-bubble"><RichText text={m.content} /></div>
                {m.plan && (
                  <PlanCard plan={m.plan} compact>
                    {m.plan.status === 'created' && m.plan.can_undo && (
                      <div className="plan-actions"><button type="button" className="danger" disabled={undoing === m.plan.id} onClick={() => void undo(m.id, m.plan as PlanView)}>{undoing === m.plan.id ? 'Undoing…' : 'Undo this plan'}</button></div>
                    )}
                  </PlanCard>
                )}
                {!!m.sources?.length && (
                  <div className="april-sources">{m.sources.map((s, i) => <span key={i} title={s.project ?? ''}>{s.type}: {s.name}</span>)}</div>
                )}
              </div>
            ))}
            {messages.length === 1 && !busy && (
              <div className="april-suggestions">{(focus ? FOCUS_SUGGESTIONS : SUGGESTIONS).map((s) => <button key={s} type="button" onClick={() => void send(s)}>{s}</button>)}</div>
            )}
            {busy && <div className="april-msg assistant"><div className="april-bubble april-typing"><i /><i /><i /></div></div>}
            <div ref={endRef} />
          </div>

          <form className="april-input" onSubmit={onSubmit}>
            <textarea ref={inputRef} rows={1} value={input} maxLength={2000} placeholder={focus ? `Ask about ${focus.name}…` : 'Ask April about your projects…'} onChange={(e) => setInput(e.target.value)} onKeyDown={onKeyDown} />
            <button type="submit" disabled={busy || !input.trim()} aria-label="Send message">➤</button>
          </form>
        </section>
      )}

      <button type="button" className={`april-ball${open ? ' is-open' : ''}`} onClick={() => setOpen((v) => !v)} aria-label={open ? 'Collapse April assistant' : 'Open April assistant'} aria-expanded={open}>
        <span className="april-ball-face">{open ? '×' : '✨'}</span>
        {!open && <span className="april-ball-label">April</span>}
      </button>
    </div>
  )
}
