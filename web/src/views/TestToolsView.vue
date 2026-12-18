<template>
  <div class="page">
    <div class="grid grid-2">
      <!-- 测试发送 -->
      <div class="card">
        <div class="card-title"><el-icon><Promotion /></el-icon>测试发送（由官方机器人代发）</div>
        <el-alert v-if="!sendAllowed" type="warning" :closable="false" show-icon style="margin-bottom: 12px"
          title="当前不可用：处于只读模式或未开启「允许下游发送」"
          description="请先在「OneBot 下联」页关闭只读模式并打开「允许下游发送消息（由官方机器人代发）」开关并保存。" />
        <el-form label-position="top">
          <el-form-item label="发送目标">
            <el-radio-group v-model="sendForm.isGroup">
              <el-radio-button :value="true">群聊</el-radio-button>
              <el-radio-button :value="false">私聊</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="sendForm.isGroup" label="选择已确认的群">
            <el-select v-model="sendForm.groupId" filterable placeholder="请选择已绑定的群" style="width: 100%" :disabled="!sendAllowed">
              <el-option v-for="g in groups" :key="g.group_id" :label="`${g.group_name || '未命名群'}（${g.group_id}）`" :value="g.group_id" />
            </el-select>
            <div class="form-tip" v-if="!groups.length">暂无已确认映射的群，请先在「映射管理」绑定真实群号。</div>
          </el-form-item>
          <el-form-item v-else label="目标 QQ 号（需已绑定映射）">
            <el-input v-model="sendForm.userId" placeholder="例如 10002" :disabled="!sendAllowed" />
          </el-form-item>
          <el-form-item label="测试文本">
            <el-input v-model="sendForm.text" type="textarea" :autosize="{ minRows: 3, maxRows: 6 }" placeholder="输入要发送的测试文本" :disabled="!sendAllowed" />
            <div class="form-tip">发送优先使用该群/用户最近的官方消息上下文做被动回复，否则尝试主动消息；若策略开启 fallback_to_onebot 且官方失败，会回退野机。结果会写入日志与消息记录。</div>
          </el-form-item>
          <el-button type="primary" :loading="sendForm.loading" :disabled="!sendAllowed" @click="doSend"><el-icon><Promotion /></el-icon>&nbsp;发送测试消息</el-button>
        </el-form>
        <pre v-if="sendForm.result" class="code-block" style="margin-top: 12px">{{ prettyJson(sendForm.result) }}</pre>
      </div>

      <!-- 官方接口查询 -->
      <div class="card">
        <div class="card-title"><el-icon><ChatDotRound /></el-icon>官方接口查询</div>
        <el-form label-position="top">
          <div class="grid grid-2">
            <el-form-item label="查询类型">
              <el-select v-model="offForm.kind" style="width: 100%">
                <el-option label="群资料 /info" value="group_info" />
                <el-option label="群机器人状态 /bot_state" value="bot_state" />
                <el-option label="群公告 /announces" value="announces" />
                <el-option label="用户资料 /info" value="user_info" />
                <el-option label="机器人自身 /users/@me" value="me" />
              </el-select>
            </el-form-item>
            <el-form-item label="openid（群或用户）" v-if="offForm.kind !== 'me'">
              <el-select v-if="offForm.kind !== 'user_info'" v-model="offForm.openid" filterable allow-create default-first-option placeholder="选择或输入 group_openid" style="width: 100%">
                <el-option v-for="g in allGroups" :key="g.group_openid" :label="`${g.group_name || '未命名'}（${g.group_openid}）`" :value="g.group_openid" />
              </el-select>
              <el-input v-else v-model="offForm.openid" placeholder="user_openid" />
            </el-form-item>
          </div>
          <el-button type="primary" :loading="offForm.loading" @click="doOfficialQuery"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
          <span class="small muted" style="margin-left: 8px">查询 group_info / bot_state 成功后会同时刷新本地群资料（群名、人数、机器人是否管理员）</span>
        </el-form>
        <pre v-if="offForm.result" class="code-block" style="margin-top: 12px">{{ prettyJson(offForm.result) }}</pre>
      </div>

      <!-- 野机接口查询 -->
      <div class="card">
        <div class="card-title"><el-icon><Connection /></el-icon>野机接口查询（OneBot 动作）</div>
        <el-form label-position="top">
          <div class="grid grid-2">
            <el-form-item label="动作">
              <el-select v-model="upForm.action" style="width: 100%">
                <el-option label="get_login_info（登录信息）" value="get_login_info" />
                <el-option label="get_status（状态）" value="get_status" />
                <el-option label="get_group_list（群列表）" value="get_group_list" />
                <el-option label="get_group_member_list（群成员）" value="get_group_member_list" />
                <el-option label="get_group_member_info（群成员信息）" value="get_group_member_info" />
                <el-option label="get_friend_list（好友列表）" value="get_friend_list" />
                <el-option label="get_stranger_info（陌生人信息）" value="get_stranger_info" />
                <el-option label="get_msg（消息）" value="get_msg" />
              </el-select>
            </el-form-item>
            <el-form-item label="group_id（群相关动作需要）">
              <el-select v-model="upForm.groupId" filterable allow-create default-first-option clearable placeholder="选择或输入真实群号" style="width: 100%">
                <el-option v-for="g in directoryGroups" :key="g.group_id" :label="`${g.group_name || '未命名'}（${g.group_id}）`" :value="String(g.group_id)" />
              </el-select>
            </el-form-item>
            <el-form-item label="user_id（成员/陌生人/消息相关需要）">
              <el-input v-model="upForm.userId" placeholder="例如 10002" />
            </el-form-item>
            <el-form-item label="message_id（get_msg 需要）">
              <el-input v-model="upForm.messageId" placeholder="OneBot 数字消息 ID" />
            </el-form-item>
          </div>
          <el-button type="primary" :loading="upForm.loading" @click="doUplinkQuery"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
          <el-button :loading="scanLoading" @click="pullDirectory"><el-icon><Download /></el-icon>&nbsp;拉取野机目录并自动配对</el-button>
        </el-form>
        <pre v-if="upForm.result" class="code-block" style="margin-top: 12px">{{ prettyJson(upForm.result) }}</pre>
      </div>

      <!-- 伪造事件注入 -->
      <div class="card">
        <div class="card-title"><el-icon><MagicStick /></el-icon>开发模式：注入伪造事件</div>
        <div class="switch-row" style="margin-bottom: 12px">
          <div>
            <div class="switch-name">启用伪造事件注入（dev.enable_fake_event_injection）</div>
            <div class="form-tip">默认关闭。仅用于本地联调与测试，生产环境请保持关闭。</div>
          </div>
          <el-switch v-model="devEnabled" @change="onToggleDev" />
        </div>
        <el-form label-position="top">
          <el-form-item label="事件来源">
            <el-radio-group v-model="injectForm.source">
              <el-radio-button value="onebot">OneBot 上联事件（message / notice）</el-radio-button>
              <el-radio-button value="official">官方事件（GROUP_AT_MESSAGE_CREATE 等）</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="injectForm.source === 'official'" label="event_type">
            <el-select v-model="injectForm.eventType" filterable allow-create default-first-option style="width: 100%">
              <el-option label="GROUP_AT_MESSAGE_CREATE" value="GROUP_AT_MESSAGE_CREATE" />
              <el-option label="GROUP_MESSAGE_CREATE" value="GROUP_MESSAGE_CREATE" />
              <el-option label="C2C_MESSAGE_CREATE" value="C2C_MESSAGE_CREATE" />
              <el-option label="GROUP_ADD_ROBOT" value="GROUP_ADD_ROBOT" />
              <el-option label="FRIEND_ADD" value="FRIEND_ADD" />
            </el-select>
          </el-form-item>
          <el-form-item :label="injectForm.source === 'official' ? '事件 data（JSON）' : 'OneBot 事件 payload（JSON）'">
            <el-input v-model="injectForm.payload" type="textarea" :autosize="{ minRows: 8, maxRows: 16 }" class="mono-input" :disabled="!devEnabled" />
          </el-form-item>
          <div class="toolbar">
            <el-button size="small" :disabled="!devEnabled" @click="fillTemplate">填入示例</el-button>
            <el-button type="primary" :loading="injectForm.loading" :disabled="!devEnabled" @click="doInject"><el-icon><MagicStick /></el-icon>&nbsp;注入事件</el-button>
          </div>
        </el-form>
        <pre v-if="injectForm.result" class="code-block" style="margin-top: 12px">{{ prettyJson(injectForm.result) }}</pre>
      </div>
    </div>

      <!-- 官方 API 工具箱：全部已适配接口 -->
      <div class="card" style="grid-column: 1 / -1">
        <div class="card-title"><el-icon><Connection /></el-icon>官方 API 工具箱（全部接口）<span class="sub">共 {{ endpoints.length }} 个已适配的 QQ 官方 OpenAPI 接口，选择后填写参数直接调用</span></div>
        <el-form label-position="top">
          <div class="grid grid-2">
            <el-form-item label="接口">
              <el-select v-model="epForm.id" filterable style="width: 100%" @change="onEndpointChange">
                <el-option-group v-for="g in endpointGroups" :key="g.group" :label="g.group">
                  <el-option v-for="e in g.items" :key="e.id" :label="`${e.method} ${e.name} — ${e.path}`" :value="e.id" />
                </el-option-group>
              </el-select>
              <div class="form-tip" v-if="currentEndpoint"><span class="mono">{{ currentEndpoint.method }} {{ currentEndpoint.path }}</span> · {{ currentEndpoint.name }}</div>
            </el-form-item>
            <el-form-item label="快速填充">
              <div class="toolbar">
                <el-select v-model="epForm.quickGroup" filterable placeholder="选择已绑定的群 → 填 group_openid" clearable style="width: 230px" @change="fillGroupOpenid">
                  <el-option v-for="g in allGroups" :key="g.group_openid" :label="`${g.group_name || '未命名'}（${g.group_id || g.virtual_id}）`" :value="g.group_openid" />
                </el-select>
                <el-select v-model="epForm.quickUser" filterable placeholder="选择已确认用户 → 填 user_openid" clearable style="width: 230px" @change="fillUserOpenid">
                  <el-option v-for="u in confirmedUsers" :key="u.openid" :label="`${u.nickname || u.openid}（${u.qq_id} · ${u.openid_type}）`" :value="u.openid" />
                </el-select>
                <el-button size="small" @click="resetEndpointValues">清空参数</el-button>
              </div>
              <div class="form-tip">group_openid 只支持官方 openid；群聊/单聊上传接口不互通；部分接口需要机器人是群管理员或已加入白名单（失败时下方会显示官方错误码的中文解释）。</div>
            </el-form-item>
          </div>
          <div v-if="currentEndpoint && currentEndpoint.params.length" class="grid grid-2">
            <el-form-item v-for="p in currentEndpoint.params" :key="p.name" :label="`${p.name}${p.required ? ' *' : ''}（${p.in === 'body' ? '请求体' : p.in === 'query' ? '查询参数' : p.in === 'path' ? '路径参数' : '请求体'}·${p.type}）`">
              <el-input v-if="p.type === 'json'" v-model="epForm.values[p.name]" type="textarea" :autosize="{ minRows: 4, maxRows: 12 }" class="mono-input" :placeholder="p.desc || 'JSON'" />
              <el-input v-else v-model="epForm.values[p.name]" :placeholder="p.desc || ''" clearable />
            </el-form-item>
          </div>
          <div v-else-if="currentEndpoint" class="form-tip" style="margin-bottom: 8px">该接口不需要参数。</div>
          <div class="toolbar">
            <el-button type="primary" :loading="epForm.loading" @click="callEndpoint"><el-icon><Promotion /></el-icon>&nbsp;调用接口</el-button>
            <span class="small muted">POST/PUT/PATCH 的「请求体」参数会自动合并成 JSON 请求体；带「请求体·json」的参数直接把 JSON 对象合并进请求体。</span>
          </div>
        </el-form>
        <pre v-if="epForm.result" class="code-block" style="margin-top: 12px">{{ prettyJson(epForm.result) }}</pre>
      </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { prettyJson } from '../utils'

const configStore = useConfigStore()
const groups = ref<any[]>([])
const allGroups = ref<any[]>([])
const directoryGroups = ref<any[]>([])
const scanLoading = ref(false)
const devEnabled = ref(false)

const sendAllowed = computed(() => {
  const d = configStore.config?.downlink || {}
  return !d.readonly && !!d.allow_downstream_send
})

const sendForm = reactive({ isGroup: true, groupId: null as any, userId: '', text: '', loading: false, result: null as any })
const offForm = reactive({ kind: 'group_info', openid: '', loading: false, result: null as any })
const upForm = reactive({ action: 'get_login_info', groupId: '', userId: '', messageId: '', loading: false, result: null as any })
const injectForm = reactive({ source: 'onebot', eventType: 'GROUP_AT_MESSAGE_CREATE', payload: '', loading: false, result: null as any })

// ---------------- 官方 API 工具箱 ----------------
const endpoints = ref<any[]>([])
const confirmedUsers = ref<any[]>([])
const epForm = reactive({ id: '', quickGroup: '', quickUser: '', values: {} as Record<string, string>, loading: false, result: null as any })
const endpointGroups = computed(() => {
  const map: Record<string, any[]> = {}
  for (const e of endpoints.value) {
    if (!map[e.group]) map[e.group] = []
    map[e.group].push(e)
  }
  return Object.keys(map).map((group) => ({ group, items: map[group] }))
})
const currentEndpoint = computed(() => endpoints.value.find((e) => e.id === epForm.id) || null)

async function loadEndpoints() {
  try {
    const r = await api('/official/endpoints')
    endpoints.value = r.items || []
    if (!epForm.id && endpoints.value.length) {
      epForm.id = endpoints.value[0].id
      onEndpointChange()
    }
  } catch {
    // ignore
  }
  try {
    const u = await api('/users', { query: { page: 1, page_size: 200, status: 'confirmed' } })
    confirmedUsers.value = (u.items || []).filter((x: any) => x.openid)
  } catch {
    // ignore
  }
}

function onEndpointChange() {
  epForm.values = {}
  epForm.result = null
  const e = currentEndpoint.value
  if (!e) return
  // 预填上次使用过的值（localStorage），方便反复调用同一接口
  try {
    const saved = JSON.parse(localStorage.getItem('qqb-ep-' + e.id) || '{}')
    epForm.values = { ...saved }
  } catch {
    epForm.values = {}
  }
}

function resetEndpointValues() {
  epForm.values = {}
  epForm.result = null
}

function fillGroupOpenid(openid: string) {
  if (!openid) return
  epForm.values['group_openid'] = openid
  epForm.values['group_id'] = openid
}

function fillUserOpenid(openid: string) {
  if (!openid) return
  epForm.values['user_openid'] = openid
  epForm.values['user_id'] = openid
  epForm.values['member_openid'] = openid
}

async function callEndpoint() {
  const e = currentEndpoint.value
  if (!e) {
    ElMessage.warning('请选择接口')
    return
  }
  epForm.loading = true
  epForm.result = null
  try {
    try { localStorage.setItem('qqb-ep-' + e.id, JSON.stringify(epForm.values)) } catch { /* ignore */ }
    const r = await api('/official/call', { method: 'POST', body: { endpoint_id: e.id, values: epForm.values } })
    epForm.result = r
    if (r.ok) ElMessage.success(`调用成功（HTTP ${r.http_status}）`)
    else ElMessage.warning(r.error || '调用失败')
  } catch (err: any) {
    ElMessage.error(err?.message || '调用失败')
  } finally {
    epForm.loading = false
  }
}

async function loadGroups() {
  try {
    const r = await api('/groups', { query: { page: 1, page_size: 500, status: 'confirmed' } })
    groups.value = r.items || []
    const all = await api('/groups', { query: { page: 1, page_size: 500 } })
    allGroups.value = all.items || []
    const dir = await api('/test/uplink', { method: 'POST', body: { action: 'get_group_list', params: {} } })
    if (dir.ok && Array.isArray(dir.data)) directoryGroups.value = dir.data
  } catch {
    // ignore
  }
}

async function doSend() {
  if (!sendAllowed.value) {
    ElMessage.warning('当前不可用：请先开启允许下游发送')
    return
  }
  if (!sendForm.text.trim()) {
    ElMessage.warning('请输入测试文本')
    return
  }
  if (sendForm.isGroup && !sendForm.groupId) {
    ElMessage.warning('请选择已确认的群')
    return
  }
  if (!sendForm.isGroup && !sendForm.userId.trim()) {
    ElMessage.warning('请输入目标 QQ 号')
    return
  }
  sendForm.loading = true
  sendForm.result = null
  try {
    const body: any = { is_group: sendForm.isGroup, text: sendForm.text.trim() }
    if (sendForm.isGroup) body.group_id = sendForm.groupId
    else body.user_id = parseInt(sendForm.userId, 10)
    const r = await api('/test/send', { method: 'POST', body })
    sendForm.result = r
    if (r.ok) ElMessage.success(`发送成功（模式：${r.result?.mode || '—'}）`)
    else ElMessage.error(r.result?.message || '发送失败')
  } catch (e: any) {
    ElMessage.error(e?.message || '发送失败')
  } finally {
    sendForm.loading = false
  }
}

async function doOfficialQuery() {
  if (offForm.kind !== 'me' && !offForm.openid.trim()) {
    ElMessage.warning('请填写或选择 openid')
    return
  }
  offForm.loading = true
  offForm.result = null
  try {
    const r = await api('/test/official/query', { method: 'POST', body: { kind: offForm.kind, openid: offForm.openid.trim() } })
    offForm.result = r
    if (r.ok) ElMessage.success('查询成功')
    else ElMessage.warning(r.error || '查询失败')
  } catch (e: any) {
    ElMessage.error(e?.message || '查询失败')
  } finally {
    offForm.loading = false
  }
}

async function doUplinkQuery() {
  upForm.loading = true
  upForm.result = null
  try {
    const params: any = {}
    if (upForm.groupId) params.group_id = parseInt(upForm.groupId, 10)
    if (upForm.userId) params.user_id = parseInt(upForm.userId, 10)
    if (upForm.messageId) params.message_id = parseInt(upForm.messageId, 10)
    const r = await api('/test/uplink', { method: 'POST', body: { action: upForm.action, params } })
    upForm.result = r
    if (r.ok) ElMessage.success('查询成功')
    else ElMessage.warning(r.error || '查询失败')
  } catch (e: any) {
    ElMessage.error(e?.message || '查询失败')
  } finally {
    upForm.loading = false
  }
}

async function pullDirectory() {
  scanLoading.value = true
  try {
    const r = await api('/test/pull_directory', { method: 'POST', body: {} })
    const s = r.summary || {}
    const m = r.match || {}
    ElMessage.success(`拉取完成：${s.groups || 0} 个群、${s.members || 0} 名成员、${s.friends || 0} 个好友；候选 +${m.groups_proposed || 0} / +${m.users_proposed || 0}`)
    await loadGroups()
  } catch (e: any) {
    ElMessage.error(e?.message || '拉取失败')
  } finally {
    scanLoading.value = false
  }
}

async function onToggleDev(val: any) {
  if (val) {
    try {
      await ElMessageBox.confirm('伪造事件注入仅用于本地联调与测试，开启后任何能访问面板的人都可以伪造入站事件。确定开启吗？', '开启开发模式', { type: 'warning', confirmButtonText: '开启', cancelButtonText: '取消' })
    } catch {
      devEnabled.value = false
      return
    }
  }
  try {
    await configStore.save({ dev: { enable_fake_event_injection: !!devEnabled.value } })
    ElMessage.success(devEnabled.value ? '已开启伪造事件注入' : '已关闭伪造事件注入')
  } catch (e: any) {
    devEnabled.value = false
    ElMessage.error(e?.message || '保存失败')
  }
}

function fillTemplate() {
  if (injectForm.source === 'onebot') {
    injectForm.payload = JSON.stringify(
      {
        time: Math.floor(Date.now() / 1000),
        self_id: 10001,
        post_type: 'message',
        message_type: 'group',
        sub_type: 'normal',
        message_id: Date.now() % 1000000000,
        group_id: 100200300,
        user_id: 10002,
        message: [{ type: 'text', data: { text: '这是一条伪造的野机群消息' } }],
        raw_message: '这是一条伪造的野机群消息',
        font: 0,
        sender: { user_id: 10002, nickname: '张三', card: '三哥', role: 'member' },
      },
      null,
      2,
    )
  } else {
    const now = new Date().toISOString()
    if (injectForm.eventType === 'GROUP_AT_MESSAGE_CREATE' || injectForm.eventType === 'GROUP_MESSAGE_CREATE') {
      injectForm.payload = JSON.stringify(
        {
          id: 'ROBOT1.0_FAKE_' + Date.now(),
          group_openid: 'FAKE_GROUP_OPENID',
          content: '<@all> 这是一条伪造的官方群消息',
          timestamp: now,
          author: { member_openid: 'FAKE_MEMBER_OPENID', username: '李四', member_nickname: '四哥', member_role: 'member' },
          attachments: [],
        },
        null,
        2,
      )
    } else if (injectForm.eventType === 'C2C_MESSAGE_CREATE') {
      injectForm.payload = JSON.stringify(
        {
          id: 'ROBOT1.0_FAKE_' + Date.now(),
          content: '这是一条伪造的官方单聊消息',
          timestamp: now,
          author: { user_openid: 'FAKE_USER_OPENID', username: '王五' },
        },
        null,
        2,
      )
    } else {
      injectForm.payload = JSON.stringify({ group_openid: 'FAKE_GROUP_OPENID', timestamp: now }, null, 2)
    }
  }
}

async function doInject() {
  injectForm.loading = true
  injectForm.result = null
  try {
    let parsed: any
    try {
      parsed = JSON.parse(injectForm.payload || '{}')
    } catch {
      ElMessage.error('JSON 解析失败，请检查格式')
      return
    }
    const body: any = { source: injectForm.source }
    if (injectForm.source === 'official') {
      body.event_type = injectForm.eventType
      body.data = parsed
    } else {
      body.payload = parsed
    }
    const r = await api('/test/inject_event', { method: 'POST', body })
    injectForm.result = r
    ElMessage.success(r.message || '已注入')
  } catch (e: any) {
    ElMessage.error(e?.message || '注入失败')
  } finally {
    injectForm.loading = false
  }
}

onMounted(async () => {
  await configStore.reload()
  devEnabled.value = !!configStore.config?.dev?.enable_fake_event_injection
  await loadGroups()
  loadEndpoints()
})
</script>

<style scoped>
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}
.switch-name {
  font-size: 13px;
  font-weight: 500;
}
.mono-input :deep(textarea) {
  font-family: 'Cascadia Code', Consolas, 'SF Mono', Menlo, monospace;
  font-size: 12px;
}
</style>
