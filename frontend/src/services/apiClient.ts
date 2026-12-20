import { API_BASE_URL } from './apiConfig'
import { getAccessToken, getAccessTokenSecondsLeft } from './auth/authTokenService'
import { endSession, refreshSession } from './auth/sessionService'

const REFRESH_BEFORE_EXPIRY_SECONDS = 60

function send(path: string, options: RequestInit) {
  const token = getAccessToken()
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return fetch(`${API_BASE_URL}${path}`, { ...options, headers })
}

export async function authorizedFetch(path: string, options: RequestInit = {}) {
  // refresh proactively when the 1-hour access token is (about to be) expired
  if (getAccessToken() && getAccessTokenSecondsLeft() < REFRESH_BEFORE_EXPIRY_SECONDS) {
    await refreshSession()
  }

  const response = await send(path, options)
  if (response.status !== 401) return response

  // token rejected (expired early, revoked...): refresh once and retry the request
  if (await refreshSession()) return send(path, options)

  endSession() // refresh token expired or revoked -> back to the login screen
  return response
}
