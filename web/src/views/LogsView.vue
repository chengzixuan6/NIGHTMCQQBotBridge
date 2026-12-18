<template>
  <div class="page">
    <div class="card">
      <div class="card-title">
        <el-icon><Document /></el-icon>消息与运行日志
        <span class="sub">实时尾随通过 WebSocket 增量推送；最多保留最近 500 条在页面中</span>
        <span class="spacer"></span>
        <div class="live-dot" :class="{ on: statusStore.wsConnected && live && !paused }">
          <span class="dot" :class="statusStore.wsConnected && live && !paused ? 'ok' : 'warn'"></span>
          {{ paused ? '已暂停追加' : live && statusStore.wsConnected ? '实时尾随中' : '未开启尾随' }}
        </div>
      </div>

      <div class="toolbar" style="margin-bottom: 12px">
        <el-input v-model="q" placeholder="搜索关键字（消息内容 / 分类）" clearable style="width: 240px" :prefix-icon="Search" @keyup.enter="searchNow" />
        <el-select v-model="levels" multiple collapse-tags placeholder="日志级别" clearable style="width: 180px" @change="searchNow">
          <el-option label="ERROR" value="ERROR" />
          <el-option label="WARNING" value="WARNING" />
          <el-option label="INFO" value="INFO" />
          <el-option label="DEBUG" value="DEBUG" />
        </el-select>
        <el-select v-model="category" placeholder="分类" clearable filterable style="width: 170px" @change="searchNow">
          <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="`${label}（${key}）`" :value="key" />
        </el-select>
        <el-button @click="searchNow"><el-icon><Search /></el-icon>&nbsp;搜索</el-button>
        <div style="flex: 1"></div>
        <div class="toolbar">
          <span class="small muted">实时尾随</span>
          <el-switch v-model="live" size="small" />
          <el-button size="small" @click="paused = !paused">{{ paused ? '继续' : '暂停' }}</el-button>
          <el-button size="small" @click="exportLogs"><el-icon><Download /></el-icon>&nbsp;导出</el-button>
          <el-button size="small" type="danger" plain @click="clearLogs"><el-icon><Delete /></el-icon>&nbsp;清空</el-button>
        </div>
      </div>

      <div class="log-meta">
        <span>当前显示 <b>{{ filteredRows.length }}</b> 条<span v-if="total"> · 服务器匹配 <b>{{ total }}</b> 条</span></span>
        <span v-if="paused" class="paused-tip">已暂停：新日志不会追加到列表（恢复后不会补回暂停期间的内容）</span>
      </div>

      <el-table v-loading="loading" :data="filteredRows" height="calc(100vh - 322px)" style="width: 100%" :row-key="(row: any) => row._key">
        <el-table-column label="时间" width="158">
          <template #default="{ row }"><span class="small mono muted">{{ fmtTime(row.ts) }}</span></template>
        </el-table-column>
        <el-table-column label="级别" width="86">
          <template #default="{ row }"><el-tag size="small" :type="levelTagType(row.level)" effect="light">{{ row.level }}</el-tag></template>
        </el-table-column>
        <el-table-column label="分类" width="128">
          <template #default="{ row }"><el-tag size="small" type="info" effect="plain">{{ categoryLabel(row.category) }}</el-tag></template>
        </el-table-column>
        <el-table-column label="内容" min-width="420">
          <template #default="{ row }">
            <div class="log-msg">{{ redactDisplay(row.message) }}</div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-tip">暂无符合条件的日志。<br /><span class="small">调整筛选条件，或等待新的消息与事件。</span></div>
        </template>
      </el-table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { api, buildQuery } from '../api'
import { useStatusStore } from '../stores/status'
import { CATEGORY_LABELS, categoryLabel, debounce, fmtTime, levelTagType } from '../utils'

const statusStore = useStatusStore()
const q = ref('')
const levels = ref<string[]>([])
const category = ref('')
const live = ref(true)
const paused = ref(false)
const loading = ref(false)
const total = ref(0)
const serverRows = ref<any[]>([])
const liveRows = ref<any[]>([])
let keySeq = 1

function decorate(e: any, prefix = 's') {
  return { ...e, _key: `${prefix}-${keySeq++}` }
}

function matches(e: any) {
  if (levels.value.length && !levels.value.includes(String(e.level || '').toUpperCase())) return false
  if (category.value && !String(e.category || '').startsWith(category.value)) return false
  if (q.value) {
    const kw = q.value.toLowerCase()
    const hay = `${e.message || ''} ${e.category || ''}`.toLowerCase()
    if (!hay.includes(kw)) return false
  }
  return true
}

const filteredRows = computed(() => liveRows.value)

async function fetchLogs() {
  loading.value = true
  try {
    const r = await api('/logs', {
      query: { page: 1, page_size: 200, q: q.value, level: levels.value.join(','), category: category.value },
    })
    serverRows.value = (r.items || []).map((e: any) => decorate(e, 's'))
    total.value = r.total || 0
    liveRows.value = serverRows.value.slice(0, 500)
  } catch (e: any) {
    ElMessage.error(e?.message || '加载日志失败')
  } finally {
    loading.value = false
  }
}

const debouncedFetch = debounce(fetchLogs, 350)
function searchNow() {
  debouncedFetch()
}
// 关键字输入防抖自动搜索
watch(q, () => {
  debouncedFetch()
})

function exportLogs() {
  const url = '/api/logs/export' + buildQuery({ q: q.value, level: levels.value.join(','), category: category.value })
  const a = document.createElement('a')
  a.href = url
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  ElMessage.success('已开始导出日志')
}

async function clearLogs() {
  try {
    await ElMessageBox.confirm('确定要清空内存中的日志缓存吗？（磁盘日志文件 logs/app.log 不受影响）', '清空日志缓存', { type: 'warning', confirmButtonText: '清空', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/logs/clear', { method: 'POST' })
    serverRows.value = []
    liveRows.value = []
    total.value = 0
    ElMessage.success('日志缓存已清空')
  } catch (e: any) {
    ElMessage.error(e?.message || '清空失败')
  }
}

function redactDisplay(msg: string) {
  return String(msg || '')
}

// 实时追加：监听 statusStore.logSeq
watch(
  () => statusStore.logSeq,
  () => {
    if (!live.value || paused.value) return
    const latest = statusStore.logs[0]
    if (!latest) return
    if (!matches(latest)) return
    const decorated = decorate(latest, 'l')
    liveRows.value = [decorated, ...liveRows.value].slice(0, 500)
  },
)

onMounted(() => {
  fetchLogs()
})
</script>

<style scoped>
.live-dot {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--muted);
  font-weight: 400;
}
.live-dot .dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #9ca3af;
}
.live-dot .dot.ok {
  background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.16);
}
.live-dot .dot.warn {
  background: #f59e0b;
}
.log-meta {
  display: flex;
  gap: 16px;
  align-items: center;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--muted);
  margin-bottom: 8px;
}
.paused-tip {
  color: var(--warn);
}
</style>
