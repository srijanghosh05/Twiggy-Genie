/** Small fetch wrapper: base URL, bearer token, and errors turned into ApiError.

The JWT lives in localStorage (simple; the trade-off vs. an httpOnly cookie is noted in
ARCHITECTURE.md). Any 401 on a request that carried a token logs the user out. */

const TOKEN_KEY = 'twiggy.token'
export const API_URL: string = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

export const tokenStore = {
  get: (): string | null => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

let onUnauthorized: (() => void) | null = null
/** Called (once per 401) when a request with a token is rejected; AuthContext logs out. */
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn
}

/** Which form field a domain error code belongs to. */
const CODE_FIELDS: Record<string, string> = { EMAIL_TAKEN: 'email' }

export class ApiError extends Error {
  status: number
  code: string
  /** Per-field messages (from FastAPI validation or a field-specific domain code). */
  fields: Record<string, string>

  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }
}

interface ValidationItem {
  loc?: (string | number)[]
  msg?: string
}

function cleanMessage(msg: string): string {
  return msg.replace(/^Value error, /, '').replace(/^Assertion failed, /, '')
}

/** Turn an error response body into an ApiError. */
export function toApiError(status: number, body: unknown): ApiError {
  const b = (body ?? {}) as { error?: { code?: string; message?: string }; detail?: unknown }
  if (b.error?.code) {
    const code = b.error.code
    const message = b.error.message ?? code
    const field = CODE_FIELDS[code]
    return new ApiError(status, code, message, field ? { [field]: message } : {})
  }
  if (Array.isArray(b.detail)) {
    const fields: Record<string, string> = {}
    const general: string[] = []
    for (const item of b.detail as ValidationItem[]) {
      const loc = (item.loc ?? []).filter((p) => p !== 'body')
      const msg = cleanMessage(item.msg ?? 'Invalid value')
      const field = loc.length ? String(loc[0]) : ''
      if (field && !(field in fields)) fields[field] = msg
      else if (!field) general.push(msg)
    }
    const message = general[0] ?? Object.values(fields)[0] ?? 'Please check the form'
    return new ApiError(status, 'VALIDATION', message, fields)
  }
  const detail = typeof b.detail === 'string' ? b.detail : ''
  return new ApiError(status, status >= 500 ? 'SERVER_ERROR' : 'HTTP_ERROR', detail || `Request failed (${status})`)
}

export interface RequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
  /** Send the stored token (default true). */
  auth?: boolean
}

/** Low-level: perform the request and return the raw Response (used for SSE streams). */
export async function rawRequest(path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = opts.auth === false ? null : tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: opts.method ?? (opts.body !== undefined ? 'POST' : 'GET'),
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'NETWORK', "Can't reach the server. Check your connection and try again.")
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const err = toApiError(res.status, body)
    if (res.status === 401 && token) {
      tokenStore.clear()
      onUnauthorized?.()
    }
    throw err
  }
  return res
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await rawRequest(path, opts)
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}
