<template>
  <div class="page" v-loading="configStore.loading">
    <div class="card">
      <div class="card-title"><el-icon><Timer /></el-icon>掉线判定阈值<span class="sub">组件状态变化会写日志并在面板右下角弹出通知</span></div>
      <el-form v-if="form" label-position="top">
        <div class="grid grid-4">
          <el-form-item label="官方网关断开后判定离线（秒）">
            <el-input-number v-model="health.official_offline_after" :min="0" :max="300" :step="1" controls-position="right" style="width: 100%" />
            <div class="form-tip">断开后的宽限时间，默认 5 秒；期间短暂抖动不视为掉线。</div>
          </el-form-item>
          <el-form-item label="野机心跳超时（秒）">
            <el-input-number v-model="health.onebot_heartbeat_timeout" :min="3" :max="3600" :step="1" controls-position="right" style="width: 100%" />
            <div class="form-tip">超过该时间未收到野机心跳 / 事件即判定心跳超时，默认 20 秒。（与「OneBot 上联」页的「心跳超时」取较小值作为实际阈值）</div>
          </el-form-item>
          <el-form-item label="野机断开后判定离线（秒）">
            <el-input-number v-model="health.onebot_offline_after" :min="0" :max="300" controls-position="right" style="width: 100%" />
            <div class="form-tip">WS 断开后的宽限时间，默认 5 秒。</div>
          </el-form-item>
          <el-form-item label="恢复时通知下游（默认关）">
            <div class="switch-row" style="padding: 6px 12px">
              <span class="small muted">组件恢复在线时向下游推送一条 notify/bridge_recovery 事件</span>
              <el-switch v-model="health.notify_on_recovery" />
            </div>
            <el-input v-model="health.recovery_text" placeholder="桥接服务已恢复" style="margin-top: 8px" :disabled="!health.notify_on_recovery" />
          </el-form-item>
        </div>
      </el-form>
    </div>

    <div class="grid grid-3" v-if="form">
      <div class="card scenario-card" v-for="s in scenarios" :key="s.key" :class="{ disabled: !form[s.key].enabled }">
        <div class="card-title">
          <el-icon><component :is="s.icon" /></el-icon>{{ s.title }}
          <span class="spacer"></span>
          <el-switch v-model="form[s.key].enabled" />
        </div>
        <div class="scenario-desc">{{ s.desc }}</div>
        <el-form label-position="top">
          <el-form-item label="提示文案模板">
            <el-input ref="textareaRefs" v-model="form[s.key].text" type="textarea" :autosize="{ minRows: 3, maxRows: 5 }" placeholder="请输入提示文案" />
            <div class="var-row">
              <span class="small muted">插入变量：</span>
              <el-button size="small" text @click="insertVar(s.key, '{component}')">{component}</el-button>
              <el-button size="small" text @click="insertVar(s.key, '{time}')">{time}</el-button>
            </div>
          </el-form-item>
          <el-form-item label="发送渠道">
            <el-radio-group v-model="form[s.key].channel" size="small">
              <el-radio-button value="onebot">通过野机</el-radio-button>
              <el-radio-button value="official">通过官方机器人</el-radio-button>
              <el-radio-button value="none">仅记录日志</el-radio-button>
            </el-radio-group>
            <div class="form-tip">{{ s.channelTip }}</div>
          </el-form-item>
          <el-form-item label="冷却时间（秒，同一群/用户）">
            <el-input-number v-model="form[s.key].cooldown_seconds" :min="0" :max="86400" controls-position="right" style="width: 100%" />
          </el-form-item>
        </el-form>
        <div class="scenario-foot">
          <el-button size="small" @click="openTest(s.key)"><el-icon><Promotion /></el-icon>&nbsp;测试发送</el-button>
          <span class="small muted">变量：<span class="mono">{component}</span> → {{ componentName(s.key) }}；<span class="mono">{time}</span> → 当前时间</span>
        </div>
      </div>
    </div>

    <div class="card" v-if="form">
      <div class="card-title"><el-icon><Warning /></el-icon>场景二：下游调用动作时组件掉线</div>
      <el-form label-position="top">
        <div class="grid grid-2">
          <el-form-item label="返回的 OneBot 失败 retcode">
            <el-input-number v-model="form.action_fail_retcode" :min="1" :max="99999" controls-position="right" style="width: 100%" />
            <div class="form-tip">下游调用的动作需要某组件在线（如 send_* 代发）而组件掉线时，返回该 retcode，并在 message / wording 字段带上提示文案。</div>
          </el-form-item>
          <el-form-item label="失败提示文案模板">
            <el-input v-model="form.action_fail_wording" placeholder="出现错误，请联系管理员（{component} 已掉线）" />
            <div class="form-tip">支持变量 <span class="mono">{component}</span>（官方机器人 / OneBot）、<span class="mono">{time}</span>。</div>
          </el-form-item>
        </div>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
        title="场景三：常见问题日志提示"
        description="官方端未收到普通群消息（群主未开启「接收全部群消息」）、群未绑定、未开启主动消息、机器人权限不足等情况，均会在日志分类「official / official_event / router / health」中给出明确中文提示，并可在「配置 / 诊断」页面查看处理建议。" />
    </div>

    <div class="save-bar card" v-if="form">
      <el-button type="primary" :loading="saving" @click="save"><el-icon><Check /></el-icon>&nbsp;保存全部配置（立即生效）</el-button>
      <el-button @click="reset">重置</el-button>
      <span class="small muted">文案、开关、冷却时间、发送渠道保存后立即生效，无需重连。</span>
    </div>

    <!-- 测试发送对话框 -->
    <el-dialog v-model="testDlg.visible" :title="`测试发送 · ${scenarioTitle(testDlg.scenario)}`" width="560px" destroy-on-close>
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 14px"
        title="测试发送会忽略在线状态与冷却时间，直接按配置的渠道与文案尝试发送一次；"
        description="通过野机发送需要填写真实群号/QQ号；通过官方机器人发送需要可用的消息上下文（msg_id）或主动消息权限。" />
      <el-form label-position="top">
        <el-form-item label="目标类型">
          <el-radio-group v-model="testDlg.is_group">
            <el-radio-button :value="true">群聊</el-radio-button>
            <el-radio-button :value="false">私聊</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <div class="grid grid-2">
          <el-form-item v-if="testDlg.is_group" label="官方群 openid（group_openid）">
            <el-input v-model="testDlg.group_openid" placeholder="通过官方机器人发送时必填" />
          </el-form-item>
          <el-form-item v-if="!testDlg.is_group" label="用户 openid（user_openid）">
            <el-input v-model="testDlg.user_openid" placeholder="通过官方机器人发送时必填" />
          </el-form-item>
          <el-form-item v-if="testDlg.is_group" label="真实群号（野机发送必填）">
            <el-input v-model="testDlg.real_group_id" placeholder="例如 100200300" />
          </el-form-item>
          <el-form-item v-if="!testDlg.is_group" label="真实 QQ 号（野机发送必填）">
            <el-input v-model="testDlg.real_user_id" placeholder="例如 10002" />
          </el-form-item>
          <el-form-item label="被动回复 msg_id（可选）">
            <el-input v-model="testDlg.msg_id" placeholder="填写已收到官方消息的 msg_id，可测试被动回复" />
          </el-form-item>
          <el-form-item label="覆盖文案（可选，留空用配置文案）">
            <el-input v-model="testDlg.text" placeholder="留空则使用上方配置的文案模板" />
          </el-form-item>
        </div>
      </el-form>
      <div v-if="testDlg.result" class="test-result">
        <el-alert :type="testDlg.result.sent ? 'success' : 'warning'" :closable="false" show-icon
          :title="testDlg.result.sent ? `已发送（渠道：${testDlg.result.channel}${testDlg.result.mode ? ' / ' + testDlg.result.mode : ''}）` : `未发送：${testDlg.result.detail}`"
          :description="`场景：${scenarioTitle(testDlg.result.scenario)}；文案：${testDlg.result.text || '（空）'}`" />
      </div>
      <template #footer>
        <el-button @click="testDlg.visible = false">关闭</el-button>
        <el-button type="primary" :loading="testDlg.loading" @click="sendTest">发送测试</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'

const configStore = useConfigStore()
const form = ref<any>(null)
const health = ref<any>({})
const saving = ref(false)
const textareaRefs = ref<any>(null)

const scenarios = [
  {
    key: 'official_down',
    title: '官方机器人掉线 · 野机在线',
    icon: 'ChatDotRound',
    desc: '有需要处理的入站消息时，尝试通过野机在收到消息的群/私聊回复提示（需要该群/用户已绑定真实号码）。',
    channelTip: '官方机器人已掉线，渠道请选择「通过野机」；选择「通过官方机器人」会因离线无法发送，「仅记录日志」则只写日志与告警。',
  },
  {
    key: 'onebot_down',
    title: 'OneBot 野机掉线 · 官方在线',
    icon: 'Connection',
    desc: '使用官方机器人对该消息的 msg_id 发送被动回复；若超出 60 分钟窗口 / 被动次数用尽，则尝试主动消息，失败则放弃并记日志。',
    channelTip: '野机已掉线，渠道请选择「通过官方机器人」；官方无法被动回复时会按策略尝试主动消息。',
  },
  {
    key: 'both_down',
    title: '两者均掉线',
    icon: 'CircleClose',
    desc: '无法向外发送任何提示，只记录错误日志并在面板弹窗告警（诊断页可见）。',
    channelTip: '两者都掉线时任何渠道都无法真正发出消息，建议保持「仅记录日志」。',
  },
]

const testDlg = reactive({
  visible: false, loading: false, scenario: 'official_down', is_group: true,
  group_openid: '', user_openid: '', real_group_id: '', real_user_id: '', msg_id: '', text: '',
  result: null as any,
})

function scenarioTitle(key: string) {
  return scenarios.find((s) => s.key === key)?.title || key
}
function componentName(key: string) {
  return key === 'official_down' ? '官方机器人' : key === 'onebot_down' ? 'OneBot' : '官方机器人与 OneBot'
}

function loadForm() {
  const on = configStore.config?.offline_notice
  const h = configStore.config?.health
  if (!on) return
  form.value = JSON.parse(JSON.stringify(on))
  health.value = JSON.parse(JSON.stringify(h || {}))
}

async function reset() {
  await configStore.reload()
  loadForm()
  ElMessage.info('已重新载入配置')
}

function insertVar(key: string, variable: string) {
  if (!form.value) return
  let text = String(form.value[key].text || '')
  if (variable === '{component}') text += componentName(key)
  else text += '{time}'
  form.value[key].text = text
}

async function save() {
  if (!form.value) return
  saving.value = true
  try {
    const payload: any = { offline_notice: form.value }
    if (health.value) payload.health = health.value
    await configStore.save(payload)
    loadForm()
    ElMessage.success('掉线提示与判定阈值已保存，立即生效')
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

function openTest(key: string) {
  testDlg.scenario = key
  testDlg.is_group = key !== 'onebot_down' ? true : false
  testDlg.group_openid = ''
  testDlg.user_openid = ''
  testDlg.real_group_id = ''
  testDlg.real_user_id = ''
  testDlg.msg_id = ''
  testDlg.text = ''
  testDlg.result = null
  testDlg.visible = true
}

async function sendTest() {
  testDlg.loading = true
  try {
    const body: any = {
      scenario: testDlg.scenario,
      is_group: testDlg.is_group,
      group_openid: testDlg.group_openid.trim() || undefined,
      user_openid: testDlg.user_openid.trim() || undefined,
      real_group_id: testDlg.real_group_id.trim() || undefined,
      real_user_id: testDlg.real_user_id.trim() || undefined,
      msg_id: testDlg.msg_id.trim() || undefined,
      text: testDlg.text.trim() || undefined,
    }
    const r = await api('/test/offline_notice', { method: 'POST', body })
    testDlg.result = r.result
    if (r.result?.sent) ElMessage.success('测试提示已发送')
    else ElMessage.warning('测试发送未成功，请查看结果详情')
  } catch (e: any) {
    ElMessage.error(e?.message || '测试发送失败')
  } finally {
    testDlg.loading = false
  }
}

onMounted(async () => {
  await configStore.reload()
  loadForm()
})
</script>

<style scoped>
.scenario-card {
  display: flex;
  flex-direction: column;
}
.scenario-card.disabled {
  opacity: 0.72;
}
.scenario-desc {
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
  margin-bottom: 10px;
  min-height: 40px;
}
.var-row {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-top: 4px;
}
.scenario-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
  margin-top: auto;
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-radius: 8px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}
.save-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 20px;
}
.test-result {
  margin-top: 4px;
}
@media (max-width: 1200px) {
  .scenario-desc {
    min-height: 0;
  }
}
</style>
