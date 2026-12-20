import { authorizedFetch } from '../apiClient'

export type PlanSummary = {
  epics: number; stories: number; tasks: number; sprints: number
  total_story_points: number; total_estimated_hours: number
  project?: { name: string; start_date: string; end_date: string } | null
  outline: { epic: string; stories: { title: string; points: number; tasks: number; sprint: string }[] }[]
  sprints_overview: { name: string; start_date: string; end_date: string; status: string; stories: number; points: number }[]
  warnings: string[]
}
export type PlanStatus = 'pending_approval' | 'creating' | 'created' | 'rejected' | 'failed' | 'undone'
export type PlanView = {
  id: string; title: string; status: PlanStatus; requires_approval: boolean; requested_by: string
  project_id?: string | null; decision_note?: string | null; error?: string | null; created_at: string
  summary: PlanSummary; can_decide: boolean; can_undo: boolean
}

export const DATA_CHANGED_EVENT = 'agile:data-changed'
export const NOTIFICATIONS_EVENT = 'agile:notifications-refresh'

async function planCall(path: string, method = 'GET', body?: unknown): Promise<PlanView> {
  const response = await authorizedFetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(detail?.detail ?? 'The request failed. Please try again.')
  }
  return response.json()
}

export const getPlan = (id: string) => planCall(`/assistant/plans/${id}`)
export const approvePlan = (id: string) => planCall(`/assistant/plans/${id}/approve`, 'POST')
export const rejectPlan = (id: string, note: string) => planCall(`/assistant/plans/${id}/reject`, 'POST', { note })
export const undoPlan = (id: string) => planCall(`/assistant/plans/${id}/undo`, 'POST')
