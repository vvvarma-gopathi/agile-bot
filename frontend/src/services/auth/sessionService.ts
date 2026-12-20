import { API_BASE_URL } from '../apiConfig'
import { clearAccessToken, saveAccessToken, type LoginResponse } from './authTokenService'

// The refresh token lives in an HttpOnly cookie (JavaScript cannot read it); we only ask the
// server to exchange it. Every successful refresh also rotates the refresh token server-side.
let inFlight: Promise<boolean> | null = null

/** Get a fresh access token. Concurrent callers share one request. Resolves false if the session is over. */
export function refreshSession(): Promise<boolean> {
  if (!inFlight) {
    inFlight = (async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/auth/refresh`, { method: 'POST', credentials: 'include' })
        if (!response.ok) return false
        const data: Partial<LoginResponse> = await response.json()
        if (!data.access_token) return false
        saveAccessToken(data.access_token)
        return true
      } catch {
        return false // network error: keep the session, the next call will try again
      }
    })().finally(() => { inFlight = null })
  }
  return inFlight
}

export function endSession() {
  clearAccessToken()
  if (window.location.pathname !== '/') window.location.assign('/')
}

/** Log out: revoke the session on the server, then forget the local token. */
export async function logoutSession() {
  try {
    await fetch(`${API_BASE_URL}/auth/logout`, { method: 'POST', credentials: 'include' })
  } finally {
    clearAccessToken()
  }
}
