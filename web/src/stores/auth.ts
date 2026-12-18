import { defineStore } from 'pinia'
import { rawPost, setCsrfToken } from '../api'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    initialized: false,
    authenticated: false,
    version: '',
    loaded: false,
  }),
  actions: {
    async refresh() {
      try {
        const resp = await fetch('/api/auth/state', { credentials: 'same-origin' })
        const data = await resp.json()
        this.initialized = !!data.initialized
        this.authenticated = !!data.authenticated
        this.version = data.version || ''
        setCsrfToken(data.csrf_token || '')
      } catch {
        this.authenticated = false
      } finally {
        this.loaded = true
      }
    },
    async setupPassword(password: string) {
      const r = await rawPost('/auth/setup', { password })
      this.initialized = true
      this.authenticated = true
      setCsrfToken(r.csrf_token || '')
    },
    async login(password: string) {
      const r = await rawPost('/auth/login', { password })
      this.authenticated = true
      setCsrfToken(r.csrf_token || '')
    },
    async logout() {
      try {
        await rawPost('/auth/logout', {})
      } catch {
        // ignore
      }
      this.authenticated = false
      setCsrfToken('')
    },
  },
})
