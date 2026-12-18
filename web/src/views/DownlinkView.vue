<template>
  <div class="page" v-loading="configStore.loading">
    <div class="grid grid-3" style="grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr)">
      <div class="card">
        <div class="card-title"><el-icon><Share /></el-icon>OneBot 下联（对外提供 OneBot v11 接口）<span class="sub">修改后保存会重启下联监听</span></div>
        <el-form v-if="form" label-position="top">
          <el-divider content-position="left">正向 WebSocket 服务</el-divider>
          <div class="grid grid-3">
            <el-form-item label="监听地址">
              <el-input v-model="form.ws_host" placeholder="127.0.0.1" />
            </el-form-item>
            <el-form-item label="监听端口">
              <el-input-number v-model="form.ws_port" :min="1" :max="65535" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="路径">
              <el-input v-model="form.ws_path" placeholder="/" />
            </el-form-item>
          </div>
          <el-form-item label="Access Token（下游连接时校验）">
            <el-input v-model="form.access_token" type="password" show-password placeholder="留空表示不鉴权（仅建议在本机监听时使用）">
              <template #append><el-button @click="genToken">随机生成</el-button></template>
            </el-input>
            <div class="form-tip">
              下游连接地址：<span class="mono">ws://{{ form.ws_host || '127.0.0.1' }}:{{ form.ws_port }}{{ form.ws_path || '/' }}</span>
              ，支持 <span class="mono">Authorization: Bearer &lt;token&gt;</span> 与 <span class="mono">?access_token=</span>。
            </div>
          </el-form-item>

          <el-divider content-position="left">只读模式与发送开关</el-divider>
          <div class="switch-list">
            <div class="switch-row">
              <div>
                <div class="switch-name">只读模式（readonly）<el-tag size="small" type="info" effect="plain" style="margin-left: 6px">默认开启</el-tag></div>
                <div class="form-tip">只推送事件、只响应查询类动作；任何 send_* 动作都返回失败（retcode=1403）。</div>
              </div>
              <el-switch v-model="form.readonly" />
            </div>
            <div class="switch-row" :class="{ danger: form.allow_downstream_send }">
              <div>
                <div class="switch-name" style="color: var(--bad)">
                  允许下游发送消息（由官方机器人代发）
                  <el-tag size="small" type="danger" effect="plain" style="margin-left: 6px">高风险</el-tag>
                </div>
                <div class="form-tip">开启后下游程序可调用 send_group_msg / send_private_msg / send_msg，由官方机器人发送（被动回复优先，否则主动消息或回退野机）。可能触发官方频控、权限限制或账号风险，请确认下游程序可信。</div>
              </div>
              <el-switch v-model="form.allow_downstream_send" @change="onToggleSend" />
            </div>
          </div>
          <el-form-item label="只读 / 拒绝发送时的提示文案（readonly_wording）" style="margin-top: 14px">
            <el-input v-model="form.readonly_wording" placeholder="本接口为只读，发送已禁用" />
            <div class="form-tip">当前有效状态：<b>{{ effectiveSend ? '下游可以发送（只读已关闭且允许发送）' : '只读 / 禁止发送' }}</b></div>
          </el-form-item>

          <el-divider content-position="left">HTTP API（可选，默认关闭）</el-divider>
          <div class="switch-row" style="margin-bottom: 12px">
            <div>
              <div class="switch-name">启用 OneBot HTTP API</div>
              <div class="form-tip">开启后单独监听一个 HTTP 端口，提供 <span class="mono">POST/GET /{action}</span>，返回 <span class="mono">{"status":"ok|failed","retcode":0,"data":...,"echo":...}</span>。</div>
            </div>
            <el-switch v-model="form.http_enabled" />
          </div>
          <div class="grid grid-2" v-if="form.http_enabled">
            <el-form-item label="HTTP 监听地址">
              <el-input v-model="form.http_host" placeholder="127.0.0.1" />
            </el-form-item>
            <el-form-item label="HTTP 监听端口">
              <el-input-number v-model="form.http_port" :min="1" :max="65535" controls-position="right" style="width: 100%" />
            </el-form-item>
          </div>

          <el-divider content-position="left">可选上报目标（默认关闭）</el-divider>
          <el-form-item label="反向 WebSocket 目标（事件推送 + 接收动作请求）">
            <div class="url-list">
              <div class="url-row" v-for="(u, i) in form.reverse_targets" :key="i">
                <el-input v-model="form.reverse_targets[i]" placeholder="ws://127.0.0.1:18765/onebot/v11/ws" />
                <el-button @click="form.reverse_targets.splice(i, 1)"><el-icon><Delete /></el-icon></el-button>
              </div>
              <el-button @click="form.reverse_targets.push('')" style="width: 100%"><el-icon><Plus /></el-icon>&nbsp;添加反向 WS 目标</el-button>
            </div>
          </el-form-item>
          <el-form-item label="HTTP POST 事件上报地址">
            <div class="url-list">
              <div class="url-row" v-for="(u, i) in form.http_post_targets" :key="i">
                <el-input v-model="form.http_post_targets[i]" placeholder="http://127.0.0.1:18765/onebot/event" />
                <el-button @click="form.http_post_targets.splice(i, 1)"><el-icon><Delete /></el-icon></el-button>
              </div>
              <el-button @click="form.http_post_targets.push('')" style="width: 100%"><el-icon><Plus /></el-icon>&nbsp;添加 HTTP POST 目标</el-button>
            </div>
            <div class="form-tip">请求头会带 <span class="mono">X-Self-ID</span> 与 <span class="mono">X-Signature: sha1=HMAC-SHA1(secret, body)</span>。</div>
          </el-form-item>
          <el-form-item label="HTTP POST 上报 Secret（HMAC-SHA1 密钥）">
            <el-input v-model="form.http_post_secret" type="password" show-password placeholder="留空则不签名" />
          </el-form-item>

          <el-divider content-position="left">其他</el-divider>
          <div class="grid grid-3">
            <el-form-item label="self_id（0 = 自动）">
              <el-input-number v-model="form.self_id" :min="0" :max="99999999999" controls-position="right" style="width: 100%" />
              <div class="form-tip">自动取野机登录的 QQ 号；当前生效 self_id：<b>{{ status.self_id || '—' }}</b></div>
            </el-form-item>
            <el-form-item label="心跳事件间隔（秒）">
              <el-input-number v-model="form.heartbeat_interval" :min="5" :max="300" controls-position="right" style="width: 100%" />
            </el-form-item>
          </div>

          <div class="save-bar">
            <el-button type="primary" :loading="saving" @click="save"><el-icon><Check /></el-icon>&nbsp;保存配置</el-button>
            <el-button @click="reset">重置</el-button>
            <span v-if="applied.length" class="applied-text">{{ applied.join('；') }}</span>
          </div>
        </el-form>
        <el-skeleton v-else :rows="8" animated />
      </div>

      <div class="side-col">
        <div class="card">
          <div class="card-title"><el-icon><Monitor /></el-icon>下联状态</div>
          <div class="state-row">
            <div class="state-label">正向 WS 服务</div>
            <el-tag :type="dl.running ? 'success' : 'danger'" effect="light" round>{{ dl.running ? '监听中' : '未运行' }}</el-tag>
          </div>
          <div class="state-row">
            <div class="state-label">下游客户端</div>
            <el-tag type="info" effect="light" round>{{ dl.client_count || 0 }} 个已连接</el-tag>
          </div>
          <div class="copy-row">
            <div class="copy-label">WS 地址</div>
            <div class="copy-val"><span class="mono ellipsis">{{ dl.ws_url || '—' }}</span><el-button text size="small" @click="copy(dl.ws_url)"><el-icon><CopyDocument /></el-icon></el-button></div>
          </div>
          <div class="copy-row">
            <div class="copy-label">Access Token</div>
            <div class="copy-val"><span class="mono ellipsis">{{ tokenPreview }}</span></div>
          </div>
          <div class="copy-row" v-if="dl.http_enabled">
            <div class="copy-label">HTTP API</div>
            <div class="copy-val"><span class="mono ellipsis">{{ dl.http_url }}/{{ '{action}' }}</span><el-button text size="small" @click="copy(dl.http_url)"><el-icon><CopyDocument /></el-icon></el-button></div>
          </div>
          <el-alert :type="effectiveSend ? 'warning' : 'info'" :closable="false" show-icon style="margin-top: 10px"
            :title="effectiveSend ? '当前允许下游发送：send_* 将由官方机器人代发' : '当前为只读模式：send_* 动作会返回 retcode=1403'" />
        </div>

        <div class="card">
          <div class="card-title"><el-icon><Link /></el-icon>下游客户端列表</div>
          <div v-if="!(dl.clients || []).length" class="empty-tip">暂无下游客户端连接<br /><span class="small">把 ws 地址和 token 配置到其他程序即可</span></div>
          <el-table v-else :data="dl.clients" size="small">
            <el-table-column label="地址" prop="address" min-width="120" show-overflow-tooltip />
            <el-table-column label="角色" width="110">
              <template #default="{ row }">{{ row.kind === 'reverse' ? '反向目标' : row.role }}</template>
            </el-table-column>
            <el-table-column label="连接时间" width="140">
              <template #default="{ row }">{{ row.connected_at ? fmtTime(row.connected_at, false) : '—' }}</template>
            </el-table-column>
          </el-table>
        </div>

        <div class="card">
          <div class="card-title"><el-icon><InfoFilled /></el-icon>下游连接示例</div>
          <pre class="code-block">ws://{{ dl.ws_url ? dl.ws_url.replace(/^ws:\/\//, '') : '127.0.0.1:5702/' }}
Header: Authorization: Bearer &lt;token&gt;
或 Query: ?access_token=&lt;token&gt;

支持动作：
  get_login_info / get_status / get_version_info
  get_group_list / get_group_info
  get_group_member_list / get_group_member_info
  get_friend_list / get_stranger_info
  get_msg / get_image
  can_send_image / can_send_record
  send_group_msg / send_private_msg / send_msg（需开启发送）</pre>
        </div>
      </div>
    </div>

    <!-- 消息路由、去重与发送策略 -->
    <div class="card" v-if="policyForm">
      <div class="card-title"><el-icon><Operation /></el-icon>消息路由、去重与发送策略<span class="sub">policy 分组，保存后立即生效</span></div>
      <el-form label-position="top">
        <div class="grid grid-4">
          <el-form-item label="入站模式（默认，可按群覆盖）">
            <el-select v-model="policyForm.inbound_mode" style="width: 100%">
              <el-option label="merge（两端合并去重）" value="merge" />
              <el-option label="official_only（只用官方入站）" value="official_only" />
              <el-option label="onebot_only（只用野机入站）" value="onebot_only" />
            </el-select>
          </el-form-item>
          <el-form-item label="两端都收到时的去重优先级">
            <el-select v-model="policyForm.inbound_preference" style="width: 100%">
              <el-option label="first_arrival（先到者推下游）" value="first_arrival" />
              <el-option label="prefer_onebot（优先野机，等待窗口）" value="prefer_onebot" />
              <el-option label="prefer_official（优先官方，等待窗口）" value="prefer_official" />
            </el-select>
          </el-form-item>
          <el-form-item label="去重窗口（秒）">
            <el-input-number v-model="policyForm.dedupe_window" :min="0" :max="30" :step="0.5" :precision="1" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="回环防护窗口（秒）">
            <el-input-number v-model="policyForm.echo_guard_seconds" :min="0" :max="300" :step="1" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="被动回复窗口（秒）">
            <el-input-number v-model="policyForm.passive_window_seconds" :min="0" :max="86400" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="群被动回复次数上限">
            <el-input-number v-model="policyForm.max_passive_replies" :min="1" :max="100" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="群管理员/群主身份上限">
            <el-input-number v-model="policyForm.max_passive_replies_admin" :min="1" :max="200" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="单聊被动回复次数上限">
            <el-input-number v-model="policyForm.max_passive_replies_c2c" :min="1" :max="100" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="每群每分钟自动回复上限（0 不限）">
            <el-input-number v-model="policyForm.auto_reply_limit" :min="0" :max="10000" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="消息记录保留天数">
            <el-input-number v-model="policyForm.message_retention_days" :min="1" :max="365" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="日志保留天数">
            <el-input-number v-model="policyForm.log_retention_days" :min="1" :max="365" controls-position="right" style="width: 100%" />
          </el-form-item>
          <el-form-item label="消息 ID 映射保留（小时，≥24）">
            <el-input-number v-model="policyForm.msg_id_retention_hours" :min="24" :max="2160" controls-position="right" style="width: 100%" />
          </el-form-item>
        </div>
        <div class="switch-list" style="margin-bottom: 14px">
          <div class="switch-row">
            <div><div class="switch-name">允许主动消息（allow_proactive）</div><div class="form-tip">被动回复超窗/次数用尽时尝试主动消息；群内主动推送默认关闭，需群主在手机 QQ 机器人设置中打开。</div></div>
            <el-switch v-model="policyForm.allow_proactive" />
          </div>
          <div class="switch-row">
            <div><div class="switch-name">允许群内主动消息（proactive_group_enabled）</div><div class="form-tip">关闭后群聊只走被动回复，不再尝试群主动消息（单聊不受影响）。</div></div>
            <el-switch v-model="policyForm.proactive_group_enabled" />
          </div>
          <div class="switch-row">
            <div><div class="switch-name">官方发送失败时回退野机（fallback_to_onebot）</div><div class="form-tip">官方失败（未绑定、无权限、网关离线、频控、主动被关闭等）时用野机 send_group_msg / send_private_msg 兜底，仅在允许下游发送时生效。</div></div>
            <el-switch v-model="policyForm.fallback_to_onebot" />
          </div>
        </div>
        <div class="grid grid-2">
          <el-form-item label="群白名单（每行一个群号，空=不限制）">
            <el-input v-model="whitelistText" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" placeholder="真实群号或虚拟群号" />
          </el-form-item>
          <el-form-item label="群黑名单（每行一个群号）">
            <el-input v-model="blacklistText" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" placeholder="真实群号或虚拟群号" />
          </el-form-item>
        </div>
        <el-form-item label="每群入站模式覆盖（per_group_overrides）">
          <div class="url-list">
            <div class="url-row" v-for="(row, i) in overrideRows" :key="i">
              <el-input v-model="row.key" placeholder="group_openid / 真实群号 / user:{openid}" style="flex: 1" />
              <el-select v-model="row.mode" style="width: 170px">
                <el-option label="merge" value="merge" />
                <el-option label="official_only" value="official_only" />
                <el-option label="onebot_only" value="onebot_only" />
              </el-select>
              <el-button @click="overrideRows.splice(i, 1)"><el-icon><Delete /></el-icon></el-button>
            </div>
            <el-button @click="overrideRows.push({ key: '', mode: 'merge' })" style="width: 100%"><el-icon><Plus /></el-icon>&nbsp;添加群覆盖</el-button>
          </div>
        </el-form-item>
        <div class="save-bar">
          <el-button type="primary" :loading="savingPolicy" @click="savePolicy"><el-icon><Check /></el-icon>&nbsp;保存策略配置</el-button>
          <el-button @click="resetPolicy">重置</el-button>
          <span v-if="policyApplied.length" class="applied-text">{{ policyApplied.join('；') }}</span>
        </div>
      </el-form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { useStatusStore } from '../stores/status'
import { copyText, fmtTime } from '../utils'

const configStore = useConfigStore()
const statusStore = useStatusStore()
const form = ref<any>(null)
const policyForm = ref<any>(null)
const whitelistText = ref('')
const blacklistText = ref('')
const overrideRows = ref<{ key: string; mode: string }[]>([])
const savingPolicy = ref(false)
const policyApplied = ref<string[]>([])
const saving = ref(false)
const applied = ref<string[]>([])

const status = computed(() => statusStore.status || {})
const dl = computed(() => status.value.downlink || {})
const cfgToken = computed(() => String(configStore.config?.downlink?.access_token || ''))
const tokenPreview = computed(() => (cfgToken.value ? '已设置（掩码显示，如需查看请重新设置）' : '未设置'))
const effectiveSend = computed(() => !!form.value && !form.value.readonly && !!form.value.allow_downstream_send)

function loadForm() {
  const d = configStore.config?.downlink
  if (!d) return
  form.value = JSON.parse(JSON.stringify(d))
  if (!Array.isArray(form.value.reverse_targets)) form.value.reverse_targets = []
  if (!Array.isArray(form.value.http_post_targets)) form.value.http_post_targets = []
}

function loadPolicy() {
  const p = configStore.config?.policy
  if (!p) return
  policyForm.value = JSON.parse(JSON.stringify(p))
  whitelistText.value = (p.whitelist || []).join('\n')
  blacklistText.value = (p.blacklist || []).join('\n')
  overrideRows.value = Object.entries(p.per_group_overrides || {}).map(([key, mode]) => ({ key, mode: String(mode) }))
}

function parseIds(text: string): number[] {
  return String(text || '')
    .split(/[\s,，;；]+/)
    .map((s) => parseInt(s.trim(), 10))
    .filter((n) => Number.isFinite(n) && n > 0)
}

async function resetPolicy() {
  await configStore.reload()
  loadPolicy()
  policyApplied.value = []
  ElMessage.info('策略配置已重新载入')
}

async function savePolicy() {
  if (!policyForm.value) return
  const overrides: Record<string, string> = {}
  for (const row of overrideRows.value) {
    const k = String(row.key || '').trim()
    if (k) overrides[k] = row.mode
  }
  const payload = { ...policyForm.value, whitelist: parseIds(whitelistText.value), blacklist: parseIds(blacklistText.value), per_group_overrides: overrides }
  savingPolicy.value = true
  try {
    const r = await configStore.save({ policy: payload })
    policyApplied.value = r.applied || []
    loadPolicy()
    ElMessage.success('策略配置已保存，立即生效')
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    savingPolicy.value = false
  }
}

async function reset() {
  await configStore.reload()
  loadForm()
  loadPolicy()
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
  ElMessage.success('已生成随机 token，保存后生效')
}

async function onToggleSend(val: any) {
  if (!val) return
  try {
    await ElMessageBox.confirm(
      '开启后，任何连接到本服务 OneBot 下联的下游程序都可以调用 send_group_msg / send_private_msg / send_msg，由官方机器人（或回退野机）代发消息。\n\n可能导致：触发官方频控、超出被动回复次数、群内主动消息被拒绝、机器人账号风险。\n\n请确认你信任所有下游程序，并了解相关风险。',
      '高风险操作确认',
      { type: 'warning', confirmButtonText: '我已了解风险，开启', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    form.value.allow_downstream_send = false
    return
  }
  if (form.value.readonly) {
    form.value.readonly = false
    ElMessage.info('已同时关闭只读模式（两开关需同时满足才能发送）')
  }
}

async function save() {
  if (!form.value) return
  if (effectiveSend.value) {
    try {
      await ElMessageBox.confirm('当前配置将允许下游代发消息，保存后立即生效。确定保存吗？', '确认保存', { type: 'warning', confirmButtonText: '保存', cancelButtonText: '取消' })
    } catch {
      return
    }
  }
  saving.value = true
  try {
    const f = JSON.parse(JSON.stringify(form.value))
    f.access_token = String(f.access_token || '').trim()
    f.reverse_targets = (f.reverse_targets || []).map((x: string) => String(x || '').trim()).filter((x: string) => x)
    f.http_post_targets = (f.http_post_targets || []).map((x: string) => String(x || '').trim()).filter((x: string) => x)
    const r = await configStore.save({ downlink: f })
    applied.value = r.applied || []
    loadForm()
    ElMessage.success('下联配置已保存' + (applied.value.length ? '：' + applied.value.join('；') : ''))
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function copy(text: string) {
  if (!text) return
  const ok = await copyText(text)
  ok ? ElMessage.success('已复制') : ElMessage.warning('复制失败，请手动选择文本复制')
}

onMounted(async () => {
  await configStore.reload()
  loadForm()
  loadPolicy()
})
</script>

<style scoped>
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
.copy-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--border);
  font-size: 13px;
}
.copy-label {
  color: var(--muted);
  white-space: nowrap;
}
.copy-val {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
  flex: 1;
  justify-content: flex-end;
}
.switch-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}
.switch-row.danger {
  border-color: rgba(220, 38, 38, 0.35);
  background: rgba(220, 38, 38, 0.05);
}
.switch-row .el-switch {
  flex: none;
}
.switch-name {
  font-size: 13px;
  font-weight: 500;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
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
@media (max-width: 1150px) {
  .grid-3 {
    grid-template-columns: 1fr !important;
  }
}
</style>
