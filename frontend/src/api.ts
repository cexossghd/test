export type Persona = {
  id: number
  username: string
  display_name: string
  role: string
  role_label: string
  title: string
  password_hint?: string
}

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : ''
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json')
  }
  const method = (options.method || 'GET').toUpperCase()
  if (method !== 'GET' && method !== 'HEAD') {
    headers.set('X-CSRFToken', csrfToken())
  }
  const response = await fetch(path, {
    credentials: 'include',
    ...options,
    headers,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(data.detail || data.reason || `请求失败 ${response.status}`)
  }
  return data as T
}

export async function ensureCsrf() {
  await api('/api/auth/csrf')
}
