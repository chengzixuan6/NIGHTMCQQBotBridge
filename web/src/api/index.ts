export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

let csrfToken = ''

export function setCsrfToken(token: string) {
  csrfToken = token || ''
}

export function getCsrfToken() {
  return csrfToken
}

interface ApiOptions {
  method?: string
  body?: any
  query?: Record<string, any>
}

export async function api<T = any>(path: string, opts: ApiOptions = {}): Promise<T> {
  let url = '/api' + path
  if (opts.query) {
    const usp = new URLSearchParams()
    for (const [k, v] of Object.entries(opts.query)) {
      if (v !== undefined && v !== null && v !== '') usp.set(k, String(v))
    }
    const qs = usp.toString()
    if (qs) url += (url.includes('?') ? '&' : '?') + qs
  }
  const method = (opts.method || 'GET').toUpperCase()
  const headers: Record<string, string> = {}
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && method !== 'HEAD') headers['X-CSRF-Token'] = csrfToken
  let resp: Response
  try {
    resp = await fetch(url, {
      method,
      headers,
      credentials: 'same-origin',
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    })
  } catch (e) {
    throw new ApiError('无法连接后端服务，请确认服务正在运行', 0)
  }
  const text = await resp.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (resp.status === 401 && !path.startsWith('/auth/')) {
    window.dispatchEvent(new CustomEvent('qqb-unauthorized'))
  }
  if (!resp.ok) {
    const msg = data?.error?.message || data?.message || data?.detail || `请求失败（HTTP ${resp.status}）`
    throw new ApiError(String(msg), resp.status)
  }
  return data as T
}

/** 不需要 CSRF 的原始 POST（登录 / 首次设置密码 / 退出） */
export async function rawPost<T = any>(path: string, body: any = {}): Promise<T> {
  let resp: Response
  try {
    resp = await fetch('/api' + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify(body),
    })
  } catch {
    throw new ApiError('无法连接后端服务，请确认服务正在运行', 0)
  }
  const text = await resp.text()
  let data: any = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!resp.ok) {
    const msg = data?.error?.message || data?.message || data?.detail || `请求失败（HTTP ${resp.status}）`
    throw new ApiError(String(msg), resp.status)
  }
  return data as T
}

export function buildQuery(query: Record<string, any>): string {
  const usp = new URLSearchParams()
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== undefined && v !== null && v !== '') usp.set(k, String(v))
  }
  const qs = usp.toString()
  return qs ? '?' + qs : ''
}
