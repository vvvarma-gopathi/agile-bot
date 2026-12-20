import { authorizedFetch } from '../apiClient'

export type AppNotification = {
  id: string; type: string; title: string; body: string
  data?: { plan_id?: string } | null; is_read: boolean; created_at: string
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error('Could not load notifications.')
  return response.json()
}

export const getNotifications = () => authorizedFetch('/notifications').then((r) => json<AppNotification[]>(r))
export const getUnreadCount = () => authorizedFetch('/notifications/unread-count').then((r) => json<{ unread: number }>(r))
export const markNotificationRead = (id: string) => authorizedFetch(`/notifications/${id}/read`, { method: 'POST' }).then((r) => json<{ unread: number }>(r))
export const markAllNotificationsRead = () => authorizedFetch('/notifications/read-all', { method: 'POST' }).then((r) => json<{ unread: number }>(r))
