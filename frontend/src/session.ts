import { reactive } from 'vue'
import { api, ensureCsrf, type Persona } from './api'

export const session = reactive<{ user: Persona | null; ready: boolean }>({
  user: null,
  ready: false,
})

export async function loadSession() {
  await ensureCsrf()
  try {
    session.user = await api<Persona>('/api/auth/me')
  } catch {
    session.user = null
  } finally {
    session.ready = true
  }
}

export async function loginAs(username: string, password: string) {
  await ensureCsrf()
  session.user = await api<Persona>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

export async function logout() {
  await api('/api/auth/logout', { method: 'POST' })
  session.user = null
}
