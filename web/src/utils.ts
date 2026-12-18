export function pad2(n: number) {
  return n < 10 ? '0' + n : '' + n
}

export function fmtTime(ts?: number | null, withSeconds = true): string {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  if (isNaN(d.getTime())) return '—'
  const base = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`
  return withSeconds ? `${base}:${pad2(d.getSeconds())}` : base
}

export function fmtClock(ts?: number | null): string {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`
}

export function fmtDuration(seconds?: number | null): string {
  const s = Math.max(0, Math.floor(seconds || 0))
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (d > 0) return `${d}天 ${h}小时 ${m}分`
  if (h > 0) return `${h}小时 ${m}分`
  if (m > 0) return `${m}分 ${sec}秒`
  return `${sec}秒`
}

export function fmtCountdown(seconds?: number | null): string {
  const s = Math.max(0, Math.floor(seconds || 0))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return `${pad2(h)}:${pad2(m)}:${pad2(sec)}`
}

export function fmtBytes(bytes?: number | null): string {
  let b = Number(bytes || 0)
  if (b < 1024) return `${b} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let i = -1
  do {
    b /= 1024
    i++
  } while (b >= 1024 && i < units.length - 1)
  return `${b.toFixed(b >= 10 ? 1 : 2)} ${units[i]}`
}

export function shortText(text?: string | null, len = 42): string {
  const s = String(text || '')
  return s.length > len ? s.slice(0, len) + '…' : s
}

export function levelTagType(level?: string): 'success' | 'info' | 'warning' | 'danger' {
  switch ((level || '').toUpperCase()) {
    case 'ERROR':
    case 'CRITICAL':
      return 'danger'
    case 'WARNING':
    case 'WARN':
      return 'warning'
    case 'DEBUG':
      return 'info'
    default:
      return 'success'
  }
}

export const CATEGORY_LABELS: Record<string, string> = {
  system: '系统',
  official: '官方机器人',
  official_event: '官方事件',
  onebot: 'OneBot 上联',
  downlink: 'OneBot 下联',
  message: '消息',
  dedupe: '去重/回环',
  router: '路由',
  mapping: '映射',
  bindcode: '绑定码',
  notice: '掉线提示',
  send: '发送',
  action: '下游动作',
  health: '健康检查',
  segment: '消息段转换',
  matcher: '自动配对',
  auth: '登录认证',
  config: '配置',
}

export function categoryLabel(cat?: string): string {
  return CATEGORY_LABELS[cat || ''] || cat || '其他'
}

export const STATUS_LABELS: Record<string, string> = {
  confirmed: '已确认',
  candidate: '候选',
  virtual: '虚拟（未绑定）',
  active: '有效',
  used: '已使用',
  expired: '已过期',
  revoked: '已撤销',
}

export function statusLabel(status?: string): string {
  return STATUS_LABELS[status || ''] || status || '—'
}

export function statusTagType(status?: string): 'success' | 'warning' | 'info' | 'danger' {
  switch (status) {
    case 'confirmed':
    case 'active':
      return 'success'
    case 'candidate':
      return 'warning'
    case 'revoked':
    case 'expired':
      return 'danger'
    default:
      return 'info'
  }
}

export const ROLE_LABELS: Record<string, string> = { owner: '群主', admin: '管理员', member: '成员' }

export function roleLabel(role?: string): string {
  return ROLE_LABELS[role || ''] || role || '成员'
}

export function debounce<T extends (...args: any[]) => any>(fn: T, wait = 300) {
  let timer: any = null
  return (...args: Parameters<T>) => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => fn(...args), wait)
  }
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // ignore
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}

export function prettyJson(obj: any): string {
  try {
    return JSON.stringify(obj, null, 2)
  } catch {
    return String(obj)
  }
}
