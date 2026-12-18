<template>
  <div class="page" v-loading="configStore.loading">
    <div class="grid grid-3" style="grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr)">
      <!-- 配置表单 -->
      <div class="card">
        <div class="card-title"><el-icon><ChatDotRound /></el-icon>官方机器人配置<span class="sub">修改后点击保存，连接参数变化会自动重连</span></div>
        <el-form v-if="form" label-position="top" class="cfg-form">
          <div class="grid grid-2">
            <el-form-item label="AppID">
              <el-input v-model="form.app_id" placeholder="在 QQ 开放平台机器人管理页面获取" clearable />
              <div class="form-tip">机器人的唯一标识（AppID），不是 QQ 号。</div>
            </el-form-item>
            <el-form-item label="AppSecret">
              <el-input v-model="form.app_secret" type="password" show-password placeholder="AppSecret（界面掩码显示，日志中不会出现）" />
              <div class="form-tip">保存后接口只会返回掩码；不修改请保持掩码原样。</div>
            </el-form-item>
          </div>

          <el-form-item label="开放平台环境">
            <div class="toolbar">
              <el-switch v-model="form.sandbox" active-text="沙箱环境" inactive-text="正式环境" inline-prompt style="--el-switch-on-color: #f59e0b" />
              <span class="muted small">当前 API 基础域名：<span class="mono">{{ currentBase }}</span></span>
            </div>
          </el-form-item>

          <el-divider content-position="left">Intents 订阅事件</el-divider>
          <div class="intent-grid">
            <div class="intent-item">
              <el-switch v-model="intentGroup" />
              <div>
                <div class="intent-name">群聊 + 单聊 <span class="mono small muted">1 &lt;&lt; 25</span></div>
                <div class="form-tip">GROUP_AT_MESSAGE_CREATE / C2C_MESSAGE_CREATE（默认开启）</div>
              </div>
            </div>
            <div class="intent-item">
              <el-switch v-model="intentInteraction" />
              <div>
                <div class="intent-name">互动事件 <span class="mono small muted">1 &lt;&lt; 26</span></div>
                <div class="form-tip">INTERACTION_CREATE（按钮 / 快捷指令等互动，默认开启）</div>
              </div>
            </div>
            <div class="intent-item">
              <el-switch v-model="form.intents_guilds" />
              <div>
                <div class="intent-name">频道相关 · 频道事件 <span class="mono small muted">1 &lt;&lt; 0</span></div>
                <div class="form-tip">GUILDS（频道机器人能力，普通群聊机器人无需开启）</div>
              </div>
            </div>
            <div class="intent-item">
              <el-switch v-model="form.intents_direct_message" />
              <div>
                <div class="intent-name">频道私信 <span class="mono small muted">1 &lt;&lt; 12</span></div>
                <div class="form-tip">DIRECT_MESSAGE</div>
              </div>
            </div>
            <div class="intent-item">
              <el-switch v-model="form.intents_public_guild_messages" />
              <div>
                <div class="intent-name">频道公开消息 <span class="mono small muted">1 &lt;&lt; 30</span></div>
                <div class="form-tip">PUBLIC_GUILD_MESSAGES</div>
              </div>
            </div>
          </div>
          <div class="intent-result">
            计算后的 intents 位掩码：<b class="mono">{{ computedIntents }}</b>
          </div>

          <el-divider content-position="left">连接与超时</el-divider>
          <div class="grid grid-3">
            <el-form-item label="token 提前刷新（秒）">
              <el-input-number v-model="form.token_refresh_ahead" :min="5" :max="3600" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="连接超时（秒）">
              <el-input-number v-model="form.connect_timeout" :min="3" :max="120" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="断线重连间隔（秒）">
              <el-input-number v-model="form.reconnect_interval" :min="1" :max="300" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="心跳 ACK 超时（秒）">
              <el-input-number v-model="form.heartbeat_timeout" :min="10" :max="600" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="API 请求超时（秒）">
              <el-input-number v-model="form.request_timeout" :min="3" :max="120" controls-position="right" style="width: 100%" />
            </el-form-item>
          </div>

          <el-divider content-position="left">可选行为</el-divider>
          <div class="switch-list">
            <div class="switch-row">
              <div>
                <div class="switch-name">接收并转发群全量消息（GROUP_MESSAGE_CREATE）</div>
                <div class="form-tip">官方只会把该事件推给已在手机 QQ 中由群主开启「接收全部群消息」的群；关闭后仅转发 @机器人 的消息。</div>
              </div>
              <el-switch v-model="form.forward_group_all_messages" />
            </div>
            <div class="switch-row">
              <div>
                <div class="switch-name">自动获取官方群资料（群名 / 人数 / 机器人权限）</div>
                <div class="form-tip">收到新群消息时调用 /v2/groups/{openid}/info 与 /bot_state，用于自动配对与被动回复次数判断。</div>
              </div>
              <el-switch v-model="form.auto_fetch_group_info" />
            </div>
            <div class="switch-row">
              <div>
                <div class="switch-name">自动获取机器人自身信息（/users/@me）</div>
                <div class="form-tip">用于在面板显示机器人 share_url 等调试信息。</div>
              </div>
              <el-switch v-model="form.auto_fetch_bot_me" />
            </div>
          </div>

          <el-collapse style="margin-top: 8px">
            <el-collapse-item title="高级：自定义 API 域名" name="api">
              <div class="grid grid-2">
                <el-form-item label="正式环境 API 基础域名">
                  <el-input v-model="form.api_base" placeholder="https://api.bot.qq.com" />
                </el-form-item>
                <el-form-item label="沙箱环境 API 基础域名">
                  <el-input v-model="form.sandbox_api_base" placeholder="https://sandbox.api.sgroup.qq.com" />
                </el-form-item>
              </div>
              <div class="form-tip">一般保持默认即可。官方接口的易变字段与错误码集中在 <span class="mono">app/official/models.py</span>。</div>
            </el-collapse-item>
          </el-collapse>

          <div class="save-bar">
            <el-button type="primary" :loading="saving" @click="save"><el-icon><Check /></el-icon>&nbsp;保存配置</el-button>
            <el-button @click="reset">重置</el-button>
            <span v-if="applied.length" class="applied-text">{{ applied.join('；') }}</span>
          </div>
        </el-form>
        <el-skeleton v-else :rows="8" animated />
      </div>

      <!-- 状态 -->
      <div class="side-col">
        <div class="card">
          <div class="card-title"><el-icon><Monitor /></el-icon>连接状态</div>
          <div class="state-row">
            <div class="state-label">网关状态</div>
            <el-tag :type="official.online ? 'success' : 'danger'" effect="light" round>{{ official.online ? '在线' : '离线' }}</el-tag>
          </div>
          <div class="state-row">
            <div class="state-label">access_token</div>
            <el-tag :type="official.token_status?.has_token ? 'success' : 'info'" effect="light" round>
              {{ official.token_status?.has_token ? '有效 · 剩余 ' + fmtCountdown(remain) : '无' }}
            </el-tag>
          </div>
          <div class="kv"><span>AppID</span><b class="mono">{{ official.configured ? (configStore.config?.official?.app_id || '—') : '未配置' }}</b></div>
          <div class="kv"><span>网关地址</span><b class="mono ellipsis" :title="official.gateway_url">{{ official.gateway_url || '—' }}</b></div>
          <div class="kv"><span>Session</span><b class="mono ellipsis">{{ official.session_id || '—' }}</b></div>
          <div class="kv"><span>心跳间隔</span><b>{{ official.heartbeat_interval ? official.heartbeat_interval + ' 秒' : '—' }}</b></div>
          <div class="kv"><span>机器人</span><b>{{ official.bot?.username || '—' }} <span class="muted small mono">{{ official.bot?.id || '' }}</span></b></div>
          <div class="kv"><span>最近连接</span><b>{{ fmtTime(official.last_connected_at) }}</b></div>
          <el-alert v-if="official.reason" :title="official.reason" type="error" :closable="false" show-icon style="margin-top: 10px" />
          <el-alert v-else-if="official.last_error" :title="official.last_error" type="warning" :closable="false" show-icon style="margin-top: 10px" />

          <div class="btn-row">
            <el-button type="primary" :disabled="official.running && official.connected" :loading="acting" @click="connect">连接</el-button>
            <el-button :disabled="!official.running" @click="disconnect">断开</el-button>
            <el-button :loading="acting" @click="refreshToken">刷新 token</el-button>
          </div>
          <div class="btn-row">
            <el-button @click="fetchMe" :loading="acting"><el-icon><User /></el-icon>&nbsp;获取机器人自身信息</el-button>
          </div>
        </div>

        <div class="card" v-if="meData">
          <div class="card-title"><el-icon><Postcard /></el-icon>机器人自身信息（/users/@me）<span class="spacer"></span><el-button text size="small" @click="meData = null">收起</el-button></div>
          <pre class="code-block">{{ prettyJson(meData) }}</pre>
          <div class="form-tip">share_url 中可能包含机器人自己的 QQ 号，仅用于调试显示；官方 openid 与真实 QQ 号无关。</div>
        </div>

        <div class="card tips-card">
          <div class="card-title"><el-icon><InfoFilled /></el-icon>说明</div>
          <ul class="tips">
            <li>官方 API 的消息接收走 <b>WebSocket 出站长连接</b>，无需公网 IP 与 Webhook。</li>
            <li>群内身份是 <span class="mono">member_openid</span>、单聊是 <span class="mono">user_openid</span>，与真实 QQ 号无关；真实号码只能来自野机映射或人工绑定。</li>
            <li>被动回复有效期 60 分钟：群聊每条消息最多 5 次（机器人是群主/管理员时 50 次），单聊最多 4 次。</li>
            <li>主动消息有严格频控（未认证机器人更低）且群内默认关闭，需群主在手机 QQ 机器人设置中打开。</li>
            <li>常见错误码：100001 频控、100016 凭证错误、40034100 主动消息超频、11253 无接口权限。</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { useStatusStore } from '../stores/status'
import { fmtCountdown, fmtTime, prettyJson } from '../utils'

const configStore = useConfigStore()
const statusStore = useStatusStore()
const form = ref<any>(null)
const saving = ref(false)
const acting = ref(false)
const applied = ref<string[]>([])
const intentGroup = ref(true)
const intentInteraction = ref(true)
const meData = ref<any>(null)
const remain = ref(0)
let timer: any = null

const status = computed(() => statusStore.status || {})
const official = computed(() => status.value.official || {})
const currentBase = computed(() => (form.value?.sandbox ? form.value?.sandbox_api_base : form.value?.api_base) || 'https://api.bot.qq.com')
const computedIntents = computed(() => {
  if (!form.value) return 0
  let v = Number(form.value.intents || 0)
  v &= ~((1 << 25) | (1 << 26))
  if (intentGroup.value) v |= 1 << 25
  if (intentInteraction.value) v |= 1 << 26
  if (form.value.intents_guilds) v |= 1 << 0
  if (form.value.intents_direct_message) v |= 1 << 12
  if (form.value.intents_public_guild_messages) v |= 1 << 30
  return v >>> 0
})

function loadForm() {
  const o = configStore.config?.official
  if (!o) return
  form.value = JSON.parse(JSON.stringify(o))
  intentGroup.value = (Number(o.intents || 0) & (1 << 25)) !== 0
  intentInteraction.value = (Number(o.intents || 0) & (1 << 26)) !== 0
}

async function reset() {
  await configStore.reload()
  loadForm()
  applied.value = []
  ElMessage.info('已重新载入配置')
}

async function save() {
  if (!form.value) return
  if (!String(form.value.app_id || '').trim() && String(form.value.app_secret || '').trim()) {
    ElMessage.warning('填写了 AppSecret 但 AppID 为空，请补全 AppID')
    return
  }
  saving.value = true
  try {
    const payload = { ...form.value, intents: computedIntents.value }
    const r = await configStore.save({ official: payload })
    applied.value = r.applied || []
    loadForm()
    ElMessage.success('官方机器人配置已保存' + (applied.value.length ? '：' + applied.value.join('；') : ''))
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function connect() {
  acting.value = true
  try {
    const r = await api('/official/connect', { method: 'POST' })
    ElMessage.success(r.message || '已发起连接')
  } catch (e: any) {
    ElMessage.error(e?.message || '连接失败')
  } finally {
    acting.value = false
  }
}

async function disconnect() {
  try {
    await ElMessageBox.confirm('确定要断开官方机器人网关连接吗？断开后将无法收发官方消息。', '断开连接', { type: 'warning', confirmButtonText: '断开', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    const r = await api('/official/disconnect', { method: 'POST' })
    ElMessage.success(r.message || '已断开')
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

async function refreshToken() {
  acting.value = true
  try {
    const r = await api('/official/refresh_token', { method: 'POST' })
    ElMessage.success(`token 已刷新，剩余约 ${Math.floor((r.token_status?.expires_in || 0) / 60)} 分钟`)
  } catch (e: any) {
    ElMessage.error(e?.message || '刷新失败')
  } finally {
    acting.value = false
  }
}

async function fetchMe() {
  acting.value = true
  try {
    const r = await api('/official/me', { method: 'POST' })
    if (r.ok) {
      meData.value = r.data
      ElMessage.success('已获取机器人自身信息')
    } else {
      ElMessage.error(r.error || '获取失败')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '获取失败')
  } finally {
    acting.value = false
  }
}

watch(
  () => official.value.token_status?.expires_in,
  (v) => {
    remain.value = Number(v || 0)
  },
  { immediate: true },
)

onMounted(async () => {
  await configStore.reload()
  loadForm()
  timer = setInterval(() => {
    if (remain.value > 0) remain.value--
  }, 1000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.cfg-form :deep(.el-form-item) {
  margin-bottom: 14px;
}
.side-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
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
.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.intent-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.intent-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
}
.intent-item .el-switch {
  margin-top: 2px;
  flex: none;
}
.intent-name {
  font-size: 13px;
  font-weight: 500;
}
.intent-result {
  margin-top: 10px;
  padding: 8px 12px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 12px;
  color: var(--muted);
}
.intent-result b {
  color: var(--text);
}
.switch-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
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
}
.switch-name {
  font-size: 13px;
  font-weight: 500;
}
.switch-row .el-switch {
  flex: none;
}
.save-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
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
.tips b {
  color: var(--text);
}
@media (max-width: 1150px) {
  .grid-3 {
    grid-template-columns: 1fr !important;
  }
  .intent-grid {
    grid-template-columns: 1fr;
  }
}
</style>
