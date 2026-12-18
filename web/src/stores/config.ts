import { defineStore } from 'pinia'
import { api } from '../api'

export const useConfigStore = defineStore('config', {
  state: () => ({
    config: null as any,
    loaded: false,
    loading: false,
  }),
  actions: {
    async reload() {
      this.loading = true
      try {
        const r = await api('/config')
        this.config = r.config
        this.loaded = true
      } finally {
        this.loading = false
      }
    },
    async ensure() {
      if (!this.loaded && !this.loading) await this.reload()
    },
    async save(patch: any) {
      const r = await api('/config', { method: 'PUT', body: { patch } })
      this.config = r.config
      this.loaded = true
      return r as { config: any; applied: string[] }
    },
  },
})
