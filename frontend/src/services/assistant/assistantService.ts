import { authorizedFetch } from '../apiClient'
import type { PlanView } from './planService'

export type ChatRole = 'user' | 'assistant'
export type ChatSource = { type?: string | null; name?: string | null; project?: string | null }
export type ChatMessage = { id: string; role: ChatRole; content: string; sources?: ChatSource[]; error?: boolean; plan?: PlanView | null }

export async function askApril(message: string, history: ChatMessage[], projectId?: string): Promise<{ reply: string; sources: ChatSource[]; plan?: PlanView | null }> {
  const response = await authorizedFetch('/assistant/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      project_id: projectId ?? null,
      history: history.filter((m) => !m.error).map(({ role, content }) => ({ role, content })),
    }),
  })
  if (response.status === 401) throw new Error('Your session expired. Please log in again.')
  if (!response.ok) throw new Error('April could not answer right now. Please try again.')
  return response.json()
}
