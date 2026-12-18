<template>
  <div class="page">
    <el-skeleton v-if="loading && !data" :rows="8" animated />

    <template v-else>
      <!-- 组件状态 -->
      <div class="grid grid-3">
        <div class="card status-card">
          <div class="head">
            <div class="icon-wrap"><el-icon><ChatDotRound /></el-icon></div>
            <div class="meta">
              <div class="name">官方机器人（QQ 开放平台）</div>
              <div class="state" :class="official.online ? 'txt-ok' : 'txt-bad'">{{ official.online ? '在线' : '离线' }}</div>
            </div>
            <div style="margin-left: auto">
              <el-tag :type="official.online ? 'success' : 'danger'" effect="light" round size="small">{{ official.online ? '网关已连接' : '未连接' }}</el-tag>
            </div>
          </div>
          <div class="detail">
            <template v-if="official.online">
              机器人：{{ official.bot?.username || official.bot?.id || '未知' }}<br />
              access_token 剩余：{{ tokenRemainText }}
            </template>
            <template v-else>{{ official.reason || (official.configured ? '等待连接…' : '尚未配置 AppID / AppSecret') }}</template>
          </div>
          <div><el-button size="small" @click="router.push('/official')">前往配置</el-button></div>
        </div>

        <div class="card status-card">
          <div class="head">
            <div class="icon-wrap" style="background: rgba(16, 185, 129, 0.12); color: #10b981"><el-icon><Connection /></el-icon></div>
            <div class="meta">
              <div class="name">OneBot 上联（野机）</div>
              <div class="state" :class="onebot.online ? 'txt-ok' : 'txt-bad'">{{ onebot.online ? '在线' : '离线' }}</div>
            </div>
            <div style="margin-left: auto">
              <el-tag :type="onebot.online ? 'success' : 'danger'" effect="light" round size="small">{{ modeLabel(onebot.mode) }}</el-tag>
            </div>
          </div>
          <div class="detail">
            <template v-if="onebot.online">
              self_id：{{ onebot.self_id || '未知' }}<br />
              昵称：{{ onebot.nickname || '未知' }} · 最近心跳：{{ fmtClock(onebot.last_heartbeat) }}
            </template>
            <template v-else>{{ onebot.reason || onebot.last_error || '等待连接…' }}</template>
          </div>
          <div><el-button size="small" @click="router.push('/uplink')">前往配置</el-button></div>
        </div>

        <div class="card status-card">
          <div class="head">
            <div class="icon-wrap" style="background: rgba(139, 92, 246, 0.12); color: #8b5cf6"><el-icon><Share /></el-icon></div>
            <div class="meta">
              <div class="name">下游 OneBot 客户端</div>
              <div class="state">{{ downlinkCount }} <span style="font-size: 13px; font-weight: 500; color: var(--muted)">个已连接</span></div>
            </div>
            <div style="margin-left: auto">
              <el-tag :type="sendAllowed ? 'warning' : 'info'" effect="light" round size="small">{{ sendAllowed ? '允许代发' : '只读模式' }}</el-tag>
            </div>
          </div>
          <div class="detail">
            监听：<span class="mono">{{ downlink.ws_url || '—' }}</span><br />
            HTTP API：{{ downlink.http_enabled ? downlink.http_url : '未开启' }}
          </div>
          <div><el-button size="small" @click="router.push('/downlink')">前往配置</el-button></div>
        </div>
      </div>

      <!-- 统计 -->
      <div class="grid grid-6">
        <div class="stat-card" v-for="s in statCards" :key="s.label">
          <div class="label"><el-icon><component :is="s.icon" /></el-icon>{{ s.label }}</div>
          <div class="value" :style="{ color: s.color }">{{ s.value }}</div>
        </div>
      </div>

      <!-- 图表 -->
      <div class="card">
        <div class="card-title"><el-icon><TrendCharts /></el-icon>最近 24 小时消息量<span class="sub">每小时统计（来自 messages 表）</span></div>
        <div ref="chartRef" class="chart"></div>
        <div v-if="!hasChartData" class="empty-tip" style="margin-top: -120px; pointer-events: none">最近 24 小时暂无消息数据</div>
      </div>

      <div class="grid grid-2">
        <!-- 最近错误 -->
        <div class="card">
          <div class="card-title"><el-icon><Warning /></el-icon>最近错误 / 失败记录<span class="spacer"></span><el-button text size="small" @click="router.push('/logs')">查看日志</el-button></div>
          <div v-if="!(data?.recent_errors || []).length" class="empty-tip">暂无错误记录 🎉</div>
          <div v-else class="error-list">
            <div class="error-row" v-for="e in data.recent_errors" :key="e.id">
              <el-tag :type="e.status === 'failed' ? 'danger' : 'warning'" size="small" effect="light">{{ e.status }}</el-tag>
              <div class="error-main">
                <div class="error-text ellipsis" :title="e.text_summary">{{ e.text_summary || '(无文本)' }}</div>
                <div class="error-sub mono ellipsis" :title="e.error">{{ e.error || e.extra?.mode || e.source }}</div>
              </div>
              <div class="error-time">{{ fmtTime(e.created_at, false) }}</div>
            </div>
          </div>
        </div>

        <!-- 当前配置摘要 -->
        <div class="card">
          <div class="card-title"><el-icon><Setting /></el-icon>当前配置摘要<span class="spacer"></span><el-button text size="small" @click="router.push('/diagnostics')">查看诊断</el-button></div>
          <div class="summary-grid">
            <div class="sum-item"><span>AppID</span><b class="mono">{{ cfg.app_id || '未填写' }}</b></div>
            <div class="sum-item"><span>AppSecret</span><b>{{ cfg.app_secret_set ? '已设置' : '未设置' }}</b></div>
            <div class="sum-item"><span>上联模式</span><b>{{ modeLabel(cfg.uplink_mode) }}</b></div>
            <div class="sum-item"><span>上联地址</span><b class="mono ellipsis" :title="String(cfg.uplink_urls)">{{ Array.isArray(cfg.uplink_urls) ? (cfg.uplink_urls.join(', ') || '未配置') : (cfg.uplink_urls || '未配置') }}</b></div>
            <div class="sum-item"><span>下联 WS</span><b class="mono ellipsis">{{ cfg.downlink_ws }}</b></div>
            <div class="sum-item"><span>下联 Token</span><b>{{ cfg.downlink_token_set ? '已设置' : '未设置' }}</b></div>
            <div class="sum-item"><span>入站模式</span><b>{{ inboundLabel(cfg.inbound_mode) }}</b></div>
            <div class="sum-item"><span>去重优先级</span><b>{{ prefLabel(cfg.inbound_preference) }}</b></div>
            <div class="sum-item"><span>只读模式</span><b>{{ cfg.readonly ? '开启（只读）' : '关闭' }}</b></div>
            <div class="sum-item"><span>允许下游发送</span><b>{{ cfg.allow_downstream_send ? '已允许' : '已禁用' }}</b></div>
            <div class="sum-item"><span>失败回退野机</span><b>{{ cfg.fallback_to_onebot ? '开启' : '关闭' }}</b></div>
            <div class="sum-item"><span>绑定指令</span><b class="mono">{{ cfg.bind_command }}</b></div>
            <div class="sum-item"><span>self_id</span><b>{{ cfg.self_id }}</b></div>
            <div class="sum-item"><span>映射</span><b>群 {{ maps.groups_confirmed ?? 0 }} 已确认 · 用户 {{ maps.users_confirmed ?? 0 }} 已确认</b></div>
          </div>
          <div class="quick-links">
            <el-button size="small" type="primary" plain @click="router.push('/chat')">在线对话</el-button>
            <el-button size="small" @click="router.push('/mappings')">映射管理</el-button>
            <el-button size="small" @click="router.push('/logs')">消息与日志</el-button>
            <el-button size="small" @click="router.push('/offline-notice')">掉线提示</el-button>
            <el-button size="small" @click="router.push('/test')">测试工具</el-button>
            <el-button size="small" @click="router.push('/diagnostics')">一键自检</el-button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts'
import { api } from '../api'
import { useStatusStore } from '../stores/status'
import { fmtClock, fmtCountdown, fmtTime } from '../utils'

const router = useRouter()
const statusStore = useStatusStore()
const data = ref<any>(null)
const loading = ref(true)
const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let resizeObserver: ResizeObserver | null = null
let themeObserver: MutationObserver | null = null
let refreshTimer: any = null

const status = computed(() => statusStore.status || data.value?.status || {})
const official = computed(() => status.value.official || {})
const onebot = computed(() => status.value.onebot || {})
const downlink = computed(() => status.value.downlink || {})
const downlinkCount = computed(() => downlink.value.client_count ?? 0)
const cfg = computed(() => data.value?.config_summary || {})
const maps = computed(() => data.value?.mappings || {})
const stats = computed(() => status.value.stats || data.value?.status?.stats || {})
const sendAllowed = computed(() => !cfg.value.readonly && !!cfg.value.allow_downstream_send)

const tokenRemainText = computed(() => {
  const t = official.value.token_status || {}
  if (!t.has_token) return '无有效 token'
  return fmtCountdown(t.expires_in || 0)
})

const statCards = computed(() => [
  { label: '今日入站消息', value: stats.value.inbound ?? 0, icon: 'Download', color: 'var(--accent)' },
  { label: '去重丢弃', value: stats.value.dedup ?? 0, icon: 'Filter', color: 'var(--warn)' },
  { label: '已推下游', value: stats.value.pushed ?? 0, icon: 'Promotion', color: 'var(--ok)' },
  { label: '失败', value: stats.value.failed ?? 0, icon: 'CircleClose', color: 'var(--bad)' },
  { label: '掉线提示', value: stats.value.offline_notices ?? 0, icon: 'Bell', color: 'var(--warn)' },
  { label: '下游代发', value: stats.value.outbound ?? 0, icon: 'Position', color: 'var(--accent)' },
])

const hasChartData = computed(() => {
  const h = data.value?.hourly || []
  return h.some((x: any) => (x.inbound || 0) + (x.pushed || 0) + (x.dedup || 0) + (x.failed || 0) > 0)
})

function modeLabel(m: string) {
  return m === 'forward' ? '正向 WS' : m === 'reverse' ? '反向 WS' : m === 'http' ? 'HTTP 查询' : m || '—'
}
function inboundLabel(m: string) {
  return m === 'merge' ? 'merge（合并去重）' : m === 'official_only' ? 'official_only' : m === 'onebot_only' ? 'onebot_only' : m || '—'
}
function prefLabel(p: string) {
  return p === 'first_arrival' ? '先到先得' : p === 'prefer_onebot' ? '优先野机' : p === 'prefer_official' ? '优先官方' : p || '—'
}

function renderChart() {
  if (!chartRef.value) return
  if (!chart) chart = echarts.init(chartRef.value)
  const hourly = data.value?.hourly || []
  const dark = document.documentElement.classList.contains('dark')
  const axisColor = dark ? '#2b3444' : '#dde2ec'
  const labelColor = dark ? '#8b95a9' : '#6b7385'
  const splitColor = dark ? '#1e2634' : '#eef1f6'
  const mk = (name: string, key: string, color: string, area = false) => ({
    name,
    type: 'line',
    smooth: 0.35,
    symbol: 'circle',
    symbolSize: 5,
    showSymbol: false,
    data: hourly.map((h: any) => h[key] || 0),
    itemStyle: { color },
    lineStyle: { color, width: 2 },
    areaStyle: area ? { color, opacity: 0.08 } : undefined,
  })
  chart.setOption(
    {
      animationDuration: 350,
      tooltip: { trigger: 'axis' },
      legend: { data: ['入站', '推送下游', '去重', '失败'], top: 2, right: 8, textStyle: { color: labelColor }, itemWidth: 16, itemHeight: 8 },
      grid: { left: 42, right: 18, top: 42, bottom: 26 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: hourly.map((h: any) => h.label),
        axisLine: { lineStyle: { color: axisColor } },
        axisTick: { show: false },
        axisLabel: { color: labelColor, interval: 2 },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: splitColor } },
        axisLabel: { color: labelColor },
      },
      series: [
        mk('入站', 'inbound', '#3b82f6', true),
        mk('推送下游', 'pushed', '#10b981'),
        mk('去重', 'dedup', '#f59e0b'),
        mk('失败', 'failed', '#ef4444'),
      ],
    },
    true,
  )
}

async function load() {
  try {
    data.value = await api('/dashboard')
    await nextTick()
    renderChart()
  } catch (e: any) {
    ElMessage.error(e?.message || '加载总览失败')
  } finally {
    loading.value = false
  }
}

function scheduleRefresh() {
  if (refreshTimer) return
  refreshTimer = setTimeout(async () => {
    refreshTimer = null
    try {
      data.value = await api('/dashboard')
      renderChart()
    } catch {
      // ignore
    }
  }, 2500)
}

watch(() => statusStore.status?.stats, scheduleRefresh, { deep: true })
watch(() => statusStore.mappingsTick, scheduleRefresh)

onMounted(async () => {
  await load()
  if (chartRef.value) {
    resizeObserver = new ResizeObserver(() => chart?.resize())
    resizeObserver.observe(chartRef.value)
  }
  themeObserver = new MutationObserver(() => renderChart())
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
})

onUnmounted(() => {
  resizeObserver?.disconnect()
  themeObserver?.disconnect()
  if (refreshTimer) clearTimeout(refreshTimer)
  chart?.dispose()
  chart = null
})
</script>

<style scoped>
.txt-ok {
  color: var(--ok);
}
.txt-bad {
  color: var(--bad);
}
.chart {
  width: 100%;
  height: 300px;
}
.error-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 320px;
  overflow-y: auto;
}
.error-row {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}
.error-main {
  flex: 1;
  min-width: 0;
}
.error-text {
  font-size: 13px;
}
.error-sub {
  font-size: 11px;
  color: var(--muted);
  margin-top: 2px;
}
.error-time {
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
  padding-top: 2px;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 18px;
}
.sum-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border);
  min-width: 0;
}
.sum-item span {
  color: var(--muted);
  white-space: nowrap;
}
.sum-item b {
  font-weight: 500;
  text-align: right;
  min-width: 0;
}
.quick-links {
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
@media (max-width: 1100px) {
  .summary-grid {
    grid-template-columns: 1fr;
  }
}
</style>
