import { defineStore } from 'pinia'
import { ElNotification } from 'element-plus'
import { api } from '../api'
import { useAuthStore } from './auth'
import { useConfigStore } from './config'

let ws: WebSocket | null = null
let reconnectTimer: any = null
let pingTimer: any = null

export const useStatusStore = defineStore('status', {
  state: () => ({
    status: null as any,
    wsConnected: false,
    logs: [] as any[],
    logSeq: 0,
    mappingsTick: 0,
    configTick: 0,
    notifyTick: 0,
    chatEvents: [] as any[],
    chatTick: 0,
    chatRecalledEvents: [] as any[],
    chatRecalledTick: 0,
  }),
  actions: {
    async fetchStatus() {
      try {
        this.status = await api('/status')
      } catch {
        // ignore
      }
    },
    connect() {
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const sock = new WebSocket(`${proto}://${location.host}/api/ws`)
      ws = sock
      sock.onopen = () => {
        this.wsConnected = true
        if (pingTimer) clearInterval(pingTimer)
        pingTimer = setInterval(() => {
          try {
            sock.send('ping')
          } catch {
            // ignore
          }
        }, 25000)
      }
      sock.onmessage = (ev) => {
        let msg: any
        try {
          msg = JSON.parse(ev.data)
        } catch {
          return
        }
        if (msg.type === 'status') {
          this.status = msg.data
        } else if (msg.type === 'log') {
          this.logs.unshift(msg.data)
          if (this.logs.length > 500) this.logs.length = 500
          this.logSeq++
        } else if (msg.type === 'notify') {
          this.notifyTick++
          const d = msg.data || {}
          ElNotification({
            title: d.title || '通知',
            message: d.message || '',
            type: d.level === 'success' ? 'success' : d.level === 'error' ? 'error' : d.level === 'warning' ? 'warning' : 'info',
            duration: 5000,
            position: 'bottom-right',
          })
        } else if (msg.type === 'chat_message') {
          const d = msg.data
          if (d) {
            this.chatEvents.unshift(d)
            if (this.chatEvents.length > 300) this.chatEvents.length = 300
            this.chatTick++
          }
        } else if (msg.type === 'chat_recalled') {
          const ev = msg.data
          if (ev) {
            this.chatRecalledEvents.unshift(ev)
            if (this.chatRecalledEvents.length > 50) this.chatRecalledEvents.length = 50
            this.chatRecalledTick++
          }
        } else if (msg.type === 'mappings_changed') {
          this.mappingsTick++
        } else if (msg.type === 'config_changed') {
          this.configTick++
          useConfigStore().reload().catch(() => {})
        }
      }
      sock.onclose = () => {
        if (ws !== sock) return
        ws = null
        this.wsConnected = false
        if (pingTimer) {
          clearInterval(pingTimer)
          pingTimer = null
        }
        if (useAuthStore().authenticated) {
          if (reconnectTimer) clearTimeout(reconnectTimer)
          reconnectTimer = setTimeout(() => this.connect(), 3000)
        }
      }
      sock.onerror = () => {
        // onclose 会处理重连
      }
    },
    disconnect() {
      if (reconnectTimer) clearTimeout(reconnectTimer)
      reconnectTimer = null
      if (pingTimer) clearInterval(pingTimer)
      pingTimer = null
      if (ws) {
        const w = ws
        ws = null
        try {
          w.close()
        } catch {
          // ignore
        }
      }
      this.wsConnected = false
    },
  },
})
