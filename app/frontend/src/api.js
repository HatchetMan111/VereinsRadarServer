export class ApiError extends Error {
  constructor(message, status, code, data) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.data = data
  }
}

export async function api(path, opts = {}) {
  const headers = { ...(opts.body ? { 'Content-Type': 'application/json' } : {}), ...(opts.headers || {}) }
  let res
  try {
    res = await fetch(path, { credentials: 'same-origin', ...opts, headers })
  } catch {
    throw new ApiError('Server nicht erreichbar. Bitte Verbindung prüfen.', 0, 'network', null)
  }
  const text = await res.text()
  let data = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text
    }
  }
  if (!res.ok) {
    if (res.status === 401) {
      window.dispatchEvent(new CustomEvent('vr-unauthorized'))
    }
    const detail = data && typeof data === 'object' ? data.detail : null
    const message =
      typeof detail === 'string'
        ? detail
        : detail?.message || (typeof data === 'string' && data) || `Anfrage fehlgeschlagen (HTTP ${res.status}).`
    throw new ApiError(message, res.status, detail?.code, detail)
  }
  return data
}
