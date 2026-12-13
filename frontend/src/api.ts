export class ApiError extends Error {
  status: number
  body: any
  constructor(status: number, body: any) {
    super(typeof body?.message === 'string' ? body.message : typeof body?.detail === 'string' ? body.detail : `요청 실패 (${status})`)
    this.status = status
    this.body = body
  }
  get violations() { return (this.body?.violations ?? []) as { code: string; message: string; overridable: boolean }[] }
  get isOverride() { return this.status === 409 && this.body?.code === 'OVERRIDE_REQUIRED' }
}

/** 로그인이 풀렸을 때(만료·로그아웃) 화면에 알리는 이벤트 */
export const AUTH_REQUIRED_EVENT = 'happiness:auth-required'

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: body !== undefined && !(body instanceof FormData) ? { 'Content-Type': 'application/json' } : undefined,
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  })
  let data: any = null
  const text = await res.text()
  if (text) { try { data = JSON.parse(text) } catch { data = { message: text.slice(0, 200) } } }
  if (res.status === 401 && data?.code === 'AUTH_REQUIRED') window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT))
  if (!res.ok) throw new ApiError(res.status, data)
  return data as T
}

export const api = {
  get: <T>(url: string) => request<T>('GET', url),
  post: <T>(url: string, body?: unknown) => request<T>('POST', url, body ?? {}),
  patch: <T>(url: string, body: unknown) => request<T>('PATCH', url, body),
  put: <T>(url: string, body: unknown) => request<T>('PUT', url, body),
  del: <T>(url: string) => request<T>('DELETE', url),
  upload: <T>(url: string, file: File, extra: Record<string, string> = {}) => {
    const fd = new FormData()
    fd.append('file', file)
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v))
    return request<T>('POST', url, fd)
  },
}

export const qs = (o: Record<string, string | number | boolean | undefined | null>) => {
  const p = new URLSearchParams()
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, String(v)) })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const won = (n: number) => `${n.toLocaleString('ko-KR')}원`
