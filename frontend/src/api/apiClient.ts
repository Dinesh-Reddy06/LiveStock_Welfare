import { supabaseAuth } from './supabaseAuth'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : 'Request failed')
    this.status = status
    this.detail = detail
  }
}

// The current access token, kept in sync by AuthContext's auth-state
// listener (see setAccessToken below).
//
// This used to call `supabaseAuth.auth.getSession()` on every single
// request. That is usually a local read, but it is still an extra async hop
// on the critical path of every call and can kick off a token-refresh
// network round trip at an arbitrary moment. Supabase already tells us the
// current token through onAuthStateChange — which fires on sign-in, sign-out
// and every refresh — so holding it here means the common path is a
// synchronous variable read.
let accessToken: string | null = null

/** Called by AuthContext whenever Supabase reports a new session (or none). */
export function setAccessToken(token: string | null): void {
  accessToken = token
}

async function authHeader(): Promise<Record<string, string>> {
  // Fallback for the narrow window before the auth listener has reported in
  // (e.g. a request fired during the very first render after a reload).
  if (accessToken === null) {
    const { data } = await supabaseAuth.auth.getSession()
    accessToken = data.session?.access_token ?? null
  }
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {}
}

async function send(path: string, options: RequestInit): Promise<Response> {
  // A FormData body (file upload) must NOT get an explicit Content-Type —
  // the browser sets one itself, including the multipart boundary. Setting
  // it manually here would break the upload.
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  const headers = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(await authHeader()),
    ...(options.headers as Record<string, string> | undefined),
  }
  return fetch(`${API_BASE_URL}${path}`, { ...options, headers })
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let res = await send(path, options)

  // The cached token can be a moment behind a refresh Supabase performed
  // without us hearing about it yet. One 401 is worth re-reading the session
  // and retrying; a second 401 is a genuine authentication failure. Retried
  // only for a body we can safely re-send (a FormData/stream body may have
  // been consumed already).
  if (res.status === 401 && !(options.body instanceof FormData)) {
    accessToken = null
    res = await send(path, options)
  }

  const contentType = res.headers.get('content-type') ?? ''
  const isJson = contentType.includes('application/json')
  const body = isJson ? await res.json() : await res.text()

  if (!res.ok) {
    const detail =
      isJson && body && typeof body === 'object' && 'detail' in (body as Record<string, unknown>)
        ? (body as Record<string, unknown>).detail
        : body
    throw new ApiError(res.status, detail)
  }
  return body as T
}

export const apiClient = {
  get: <T>(path: string) => request<T>(path, { method: 'GET' }),
  post: <T>(path: string, data: unknown) =>
    request<T>(path, { method: 'POST', body: JSON.stringify(data) }),
  put: <T>(path: string, data: unknown) =>
    request<T>(path, { method: 'PUT', body: JSON.stringify(data) }),
  delete: <T = void>(path: string) => request<T>(path, { method: 'DELETE' }),
  // Photo/video evidence upload — multipart/form-data with a single "file"
  // field, matching the backend's `file: UploadFile = File(...)` parameter.
  uploadFile: <T>(path: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<T>(path, { method: 'POST', body: formData })
  },
  // PHASE 2 (2026), item 2/3: a verification document upload also carries a
  // `document_type` form field alongside the file, matching
  // POST /profiles/me/documents's `document_type: str = Form(...)` param.
  uploadFileWithFields: <T>(path: string, file: File, fields: Record<string, string>) => {
    const formData = new FormData()
    for (const [key, value] of Object.entries(fields)) formData.append(key, value)
    formData.append('file', file)
    return request<T>(path, { method: 'POST', body: formData })
  },
  // PHASE 2 (2026), item 7: the admin document viewer needs the actual file
  // bytes (never a public URL — see verification_service.py), fetched
  // through the same bearer-token auth as every other call and handed back
  // as a Blob the caller can open via URL.createObjectURL(). Bypasses
  // request() above because that function always tries to parse a JSON or
  // text body, which would corrupt binary content.
  getBlob: async (path: string): Promise<Blob> => {
    const res = await fetch(`${API_BASE_URL}${path}`, { headers: await authHeader() })
    if (!res.ok) {
      let detail: unknown = res.statusText
      try {
        detail = await res.json()
      } catch {
        // response wasn't JSON — keep statusText
      }
      throw new ApiError(res.status, detail)
    }
    return res.blob()
  },
}
