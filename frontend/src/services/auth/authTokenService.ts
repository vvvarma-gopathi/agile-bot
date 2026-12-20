const ACCESS_TOKEN_COOKIE = 'agile_bot_access_token'
// The JWT itself expires after 1 hour (its `exp` claim decides when to refresh). The cookie outlives it
// (same 7 days as the refresh token) so a returning user can be silently re-authenticated.
const ACCESS_TOKEN_MAX_AGE = 7 * 24 * 60 * 60

export type LoginResponse = {
  access_token: string
  token_type: string
  expires_in?: number
}

export function saveAccessToken(token: string) {
  const secureFlag = window.location.protocol === 'https:' ? '; Secure' : ''
  document.cookie = `${ACCESS_TOKEN_COOKIE}=${encodeURIComponent(token)}; Max-Age=${ACCESS_TOKEN_MAX_AGE}; Path=/; SameSite=Lax${secureFlag}`
}

export function getAccessToken() {
  const tokenCookie = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith(`${ACCESS_TOKEN_COOKIE}=`))

  return tokenCookie ? decodeURIComponent(tokenCookie.split('=').slice(1).join('=')) : null
}

/** Seconds until the access token's `exp` (negative if already expired, 0 if unreadable). */
export function getAccessTokenSecondsLeft() {
  const payload = getAccessToken()?.split('.')[1]
  if (!payload) return 0
  try {
    const normalized = payload.replace(/-/g, '+').replace(/_/g, '/')
    const claims = JSON.parse(atob(normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '='))) as { exp?: number }
    return typeof claims.exp === 'number' ? claims.exp - Date.now() / 1000 : 0
  } catch {
    return 0
  }
}

export function getAccessTokenUserId() {
  const token = getAccessToken()
  const payload = token?.split('.')[1]
  if (!payload) return ''

  try {
    const normalizedPayload = payload.replace(/-/g, '+').replace(/_/g, '/')
    const decodedPayload = atob(normalizedPayload.padEnd(Math.ceil(normalizedPayload.length / 4) * 4, '='))
    const claims: unknown = JSON.parse(decodedPayload)
    if (!claims || typeof claims !== 'object') return ''

    const record = claims as Record<string, unknown>
    for (const key of ['user_id', 'userId', 'id', 'sub']) {
      if (typeof record[key] === 'string') return record[key]
    }
  } catch {
    return ''
  }

  return ''
}

export function clearAccessToken() {
  document.cookie = `${ACCESS_TOKEN_COOKIE}=; Max-Age=0; Path=/; SameSite=Lax`
}
