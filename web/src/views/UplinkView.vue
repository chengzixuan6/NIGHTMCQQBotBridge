<template>
  <div class="page" v-loading="configStore.loading">
    <div class="grid grid-3" style="grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr)">
      <div class="card">
        <div class="card-title"><el-icon><Connection /></el-icon>OneBot 上联（连接野机，采集真实 QQ 号 / 群号）<span class="sub">保存后自动重连</span></div>
        <el-form v-if="form" label-position="top">
          <el-form-item label="连接方式">
            <el-radio-group v-model="form.mode">
              <el-radio-button value="forward">正向 WebSocket（我方作为客户端）</el-radio-button>
              <el-radio-button value="reverse">反向 WebSocket（我方监听，野机连进来）</el-radio-button>
              <el-radio-button value="http">HTTP 查询（只调用动作，不收事件）</el-radio-button>
            </el-radio-group>
            <div class="form-tip" style="width: 100%">
              {{ form.mode === 'forward' ? '适合 NapCat / Lagrange 已开启正向 WebSocket 服务的情况：填写野机的 ws 地址（如 ws://127.0.0.1:3001），支持多个地址轮询自动重连。' : form.mode === 'reverse' ? '我方在下面填写的地址与端口上监听 WebSocket，需在野机（NapCat / Lagrange）里配置反向 WebSocket 指向这里，并校验 X-Self-ID / X-Client-Role 与 access_token。' : '仅通过 HTTP POST 调用野机的 OneBot 动作（如 http://127.0.0.1:3000），不接收事件；在线状态由 get_status 轮询判断。' }}
            </div>
          </el-form-item>

          <!-- 正向 -->
          <template v-if="form.mode === 'forward'">
            <el-form-item label="野机 WebSocket 地址列表">
              <div class="url-list">
                <div class="url-row" v-for="(u, i) in form.urls" :key="i">
                  <el-input v-model="form.urls[i]" placeholder="ws://127.0.0.1:3001" />
                  <el-button :disabled="form.urls.length <= 1" @click="form.urls.splice(i, 1)"><el-icon><Delete /></el-icon></el-button>
                </div>
                <el-button @click="form.urls.push('')" style="width: 100%"><el-icon><Plus /></el-icon>&nbsp;添加地址</el-button>
              </div>
              <div class="form-tip">多个地址会按顺序尝试，连接失败自动切换下一个；重连时从头轮询。</div>
            </el-form-item>
          </template>

          <!-- 反向 -->
          <template v-if="form.mode === 'reverse'">
            <div class="grid grid-3">
              <el-form-item label="监听地址">
                <el-input v-model="form.reverse_host" placeholder="127.0.0.1" />
              </el-form-item>
              <el-form-item label="监听端口">
                <el-input-number v-model="form.reverse_port" :min="1" :max="65535" controls-position="right" style="width: 100%" />
              </el-form-item>
              <el-form-item label="路径">
                <el-input v-model="form.reverse_path" placeholder="/onebot/v11/ws" />
              </el-form-item>
            </div>
            <div class="form-tip" style="margin-top: -8px; margin-bottom: 12px">
              野机反向 WebSocket 地址填：<span class="mono">ws://{{ form.reverse_host }}:{{ form.reverse_port }}{{ form.reverse_path }}</span>
              （如果填 access_token，野机需带 Authorization: Bearer &lt;token&gt; 或 ?access_token=）
            </div>
          </template>

          <!-- HTTP -->
          <template v-if="form.mode === 'http'">
            <el-form-item label="野机 HTTP API 地址">
              <el-input v-model="form.http_url" placeholder="http://127.0.0.1:3000" />
              <div class="form-tip">将调用 <span class="mono">{地址}/{action}</span>（POST JSON），例如 http://127.0.0.1:3000/get_group_list。</div>
            </el-form-item>
          </template>

          <el-form-item label="Access Token（与野机约定的鉴权令牌）">
            <el-input v-model="form.access_token" type="password" show-password placeholder="留空表示不使用鉴权">
              <template #append>
                <el-button @click="genToken">随机生成</el-button>
              </template>
            </el-input>
            <div class="form-tip">支持请求头 <span class="mono">Authorization: Bearer &lt;token&gt;</span> 与 <span class="mono">?access_token=</span> 两种方式。给野机配置相同的 token 即可。</div>
          </el-form-item>

          <el-divider content-position="left">连接与采集</el-divider>
          <div class="grid grid-3">
            <el-form-item label="重连间隔（秒）">
              <el-input-number v-model="form.reconnect_interval" :min="1" :max="300" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="心跳超时（秒）">
              <el-input-number v-model="form.heartbeat_timeout" :min="5" :max="600" controls-position="right" style="width: 100%" />
              <div class="form-tip">与「掉线提示」页的心跳阈值取较小值作为掉线判定。</div>
            </el-form-item>
            <el-form-item label="动作超时（秒）">
              <el-input-number v-model="form.action_timeout" :min="1" :max="120" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="定时拉取群/成员/好友间隔（秒，0 关闭）">
              <el-input-number v-model="form.pull_interval" :min="0" :max="86400" controls-position="right" style="width: 100%" />
              <div class="form-tip">连接成功后会自动拉取一次目录（get_login_info / get_group_list / get_group_member_list / get_friend_list）。</div>
            </el-form-item>
          </div>

          <el-form-item label="忽略的发送者 QQ 号（ignore_sender_ids）">
            <el-select v-model="ignoreStr" multiple filterable allow-create default-first-option placeholder="输入 QQ 号后回车添加，例如机器人自身 QQ" style="width: 100%">
              <el-option v-for="v in ignoreStr" :key="v" :label="v" :value="v" />
            </el-select>
            <div class="form-tip">用于防止把机器人自己绑成用户或形成回环。开启「自动学习 self_id」时，野机的登录 QQ 号会自动加入。</div>
          </el-form-item>
          <el-form-item>
            <div class="switch-row">
              <div>
                <div class="switch-name">自动学习 self_id 并加入忽略名单</div>
                <div class="form-tip">连接野机后通过 get_login_info 获取其 QQ 号，写入忽略名单并作为默认 self_id。</div>
              </div>
              <el-switch v-model="form.auto_learn_self_id" />
            </div>
          </el-form-item>

          <div class="save-bar">
            <el-button type="primary" :loading="saving" @click="save"><el-icon><Check /></el-icon>&nbsp;保存配置</el-button>
            <el-button @click="reset">重置</el-button>
            <el-button :loading="testing" @click="testConn">测试连接</el-button>
            <el-button :loading="pulling" @click="pullDir"><el-icon><Download /></el-icon>&nbsp;拉取群列表 / 成员</el-button>
            <span v-if="applied.length" class="applied-text">{{ applied.join('；') }}</span>
          </div>
        </el-form>
        <el-skeleton v-else :rows="8" animated />
      </div>

      <div class="side-col">
        <div class="card">
          <div class="card-title"><el-icon><Monitor /></el-icon>上联状态</div>
          <div class="state-row">
            <div class="state-label">连接状态</div>
            <el-tag :type="up.online ? 'success' : 'danger'" effect="light" round>{{ up.online ? '在线' : '离线' }}</el-tag>
          </div>
          <div class="kv"><span>连接方式</span><b>{{ modeText }}</b></div>
          <div class="kv"><span>野机 self_id</span><b class="mono">{{ up.self_id || '—' }}</b></div>
          <div class="kv"><span>野机昵称</span><b>{{ up.nickname || '—' }}</b></div>
          <div class="kv"><span>最近心跳</span><b>{{ fmtTime(up.last_heartbeat) }} <span class="muted small">（{{ agoText }}）</span></b></div>
          <div class="kv"><span>连接建立</span><b>{{ fmtTime(up.connected_since) }}</b></div>
          <div class="kv"><span>当前连接地址</span><b class="mono ellipsis" :title="(up.connected_urls || []).join(', ')">{{ (up.connected_urls || []).join(', ') || '—' }}</b></div>
          <div class="kv"><span>最近拉取</span><b>{{ pullText }}</b></div>
          <el-alert v-if="up.reason || up.last_error" :title="up.reason || up.last_error" type="warning" :closable="false" show-icon style="margin-top: 10px" />
        </div>

        <div class="card" v-if="(up.clients || []).length">
          <div class="card-title"><el-icon><Link /></el-icon>已连接的野机客户端 / 反向连接</div>
          <el-table :data="up.clients" size="small">
            <el-table-column label="来源" prop="origin" min-width="120" show-overflow-tooltip />
            <el-table-column label="角色" prop="role" width="96" />
            <el-table-column label="self_id" width="90">
              <template #default="{ row }">{{ row.self_id || '—' }}</template>
            </el-table-column>
            <el-table-column label="连接时间" width="140">
              <template #default="{ row }">{{ fmtTime(row.connected_at, false) }}</template>
            </el-table-column>
          </el-table>
        </div>

        <div class="card">
          <div class="card-title"><el-icon><InfoFilled /></el-icon>采集哪些数据</div>
          <ul class="tips">
            <li>真实群号、群名、人数、群主（<span class="mono">get_group_list</span> / <span class="mono">get_group_info</span>）</li>
            <li>群成员真实 QQ 号、群名片、昵称、角色、入群时间（<span class="mono">get_group_member_list</span>）</li>
            <li>好友列表（<span class="mono">get_friend_list</span>）与陌生人资料（<span class="mono">get_stranger_info</span>）</li>
            <li>在线状态、最后心跳时间、握手信息 self_id 实时显示</li>
            <li>这些目录数据用于 ID 映射、名称补齐与自动配对；可在「映射管理 → 从野机拉取群列表并扫描」手动触发</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { useStatusStore } from '../stores/status'
import { fmtTime } from '../utils'

const configStore = useConfigStore()
const statusStore = useStatusStore()
const form = ref<any>(null)
const ignoreStr = ref<string[]>([])
const saving = ref(false)
const testing = ref(false)
const pulling = ref(false)
const applied = ref<string[]>([])
const nowTick = ref(Date.now())
let timer: any = null

const status = computed(() => statusStore.status || {})
const up = computed(() => status.value.onebot || {})
const modeText = computed(() => {
  const m = up.value.mode || form.value?.mode
  return m === 'forward' ? '正向 WebSocket' : m === 'reverse' ? '反向 WebSocket' : m === 'http' ? 'HTTP 查询' : m || '—'
})
const agoText = computed(() => {
  if (!up.value.last_heartbeat) return '从未'
  const sec = Math.max(0, Math.floor(nowTick.value / 1000 - up.value.last_heartbeat))
  return sec <= 1 ? '刚刚' : `${sec} 秒前`
})
const pullText = computed(() => {
  const p = up.value.last_pull || {}
  if (!p || !p.groups && !p.friends) return '—'
  return `${p.groups || 0} 群 / ${p.members || 0} 成员 / ${p.friends || 0} 好友`
})

function loadForm() {
  const u = configStore.config?.uplink
  if (!u) return
  form.value = JSON.parse(JSON.stringify(u))
  if (!Array.isArray(form.value.urls) || form.value.urls.length === 0) form.value.urls = ['']
  ignoreStr.value = (u.ignore_sender_ids || []).map((x: any) => String(x))
}

async function reset() {
  await configStore.reload()
  loadForm()
  applied.value = []
  ElMessage.info('已重新载入配置')
}

function genToken() {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
  let s = ''
  const arr = new Uint32Array(24)
  crypto.getRandomValues(arr)
  for (let i = 0; i < 24; i++) s += chars[arr[i] % chars.length]
  if (form.value) form.value.access_token = s
  ElMessage.success('已生成随机 token，请保存后同步配置到野机')
}

function payload() {
  const f = JSON.parse(JSON.stringify(form.value))
  f.urls = (f.urls || []).map((x: string) => String(x || '').trim()).filter((x: string) => x)
  f.access_token = String(f.access_token || '').trim()
  f.ignore_sender_ids = ignoreStr.value.map((x) => parseInt(x, 10)).filter((n) => Number.isFinite(n) && n > 0)
  return f
}

async function save() {
  if (!form.value) return
  if (form.value.mode === 'forward' && payload().urls.length === 0) {
    ElMessage.warning('正向 WebSocket 模式至少需要填写一个野机地址')
    return
  }
  saving.value = true
  try {
    const r = await configStore.save({ uplink: payload() })
    applied.value = r.applied || []
    loadForm()
    ElMessage.success('上联配置已保存' + (applied.value.length ? '：' + applied.value.join('；') : ''))
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function testConn() {
  testing.value = true
  try {
    const st = await api('/status')
    statusStore.status = st
    if (st.onebot?.online) {
      ElMessage.success(`连接正常：self_id=${st.onebot.self_id || '未知'}，昵称=${st.onebot.nickname || '未知'}`)
    } else {
      ElMessage.warning(`当前未连接：${st.onebot?.reason || st.onebot?.last_error || '未知原因'}`)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '测试失败')
  } finally {
    testing.value = false
  }
}

async function pullDir() {
  pulling.value = true
  try {
    const r = await api('/test/pull_directory', { method: 'POST', body: {} })
    const s = r.summary || {}
    const m = r.match || {}
    ElMessage.success(`拉取完成：${s.groups || 0} 个群、${s.members || 0} 名群成员、${s.friends || 0} 个好友；自动配对新增群候选 ${m.groups_proposed || 0}、用户候选 ${m.users_proposed || 0}`)
  } catch (e: any) {
    ElMessage.error(e?.message || '拉取失败')
  } finally {
    pulling.value = false
  }
}

onMounted(async () => {
  await configStore.reload()
  loadForm()
  timer = setInterval(() => (nowTick.value = Date.now()), 1000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.side-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}
.url-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.url-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.state-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px dashed var(--border);
}
.state-label {
  color: var(--muted);
  font-size: 13px;
}
.kv {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  font-size: 13px;
  border-bottom: 1px dashed var(--border);
  min-width: 0;
}
.kv span {
  color: var(--muted);
  white-space: nowrap;
}
.kv b {
  font-weight: 500;
  min-width: 0;
  text-align: right;
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  width: 100%;
}
.switch-name {
  font-size: 13px;
  font-weight: 500;
}
.save-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  flex-wrap: wrap;
}
.applied-text {
  font-size: 12px;
  color: var(--muted);
}
.tips {
  margin: 0;
  padding-left: 18px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.85;
}
@media (max-width: 1150px) {
  .grid-3 {
    grid-template-columns: 1fr !important;
  }
}
</style>
