<template>
  <div class="page">
    <div class="card">
      <div class="card-title">
        <el-icon><FirstAidKit /></el-icon>配置自检 / 诊断
        <span class="sub">检查 token、网关、野机、映射、群权限、全量消息与主动消息开关等</span>
        <span class="spacer"></span>
        <el-button type="primary" :loading="loading" @click="run"><el-icon><Refresh /></el-icon>&nbsp;一键自检</el-button>
      </div>
      <div class="diag-summary" v-if="data">
        <el-tag type="danger" effect="light" round size="large" v-if="data.summary.errors">{{ data.summary.errors }} 项错误</el-tag>
        <el-tag type="warning" effect="light" round size="large" v-if="data.summary.warnings">{{ data.summary.warnings }} 项警告</el-tag>
        <el-tag type="success" effect="light" round size="large" v-if="!data.summary.errors && !data.summary.warnings">全部通过</el-tag>
        <span class="small muted">共 {{ data.summary.total }} 项 · 生成于 {{ fmtTime(data.generated_at) }}</span>
      </div>
    </div>

    <el-skeleton v-if="loading && !data" :rows="10" animated />
    <div v-else-if="data" class="diag-list">
      <div class="diag-item" v-for="it in data.items" :key="it.key">
        <el-icon class="diag-icon" :class="'diag-' + it.status">
          <CircleCheckFilled v-if="it.status === 'ok'" />
          <WarningFilled v-else-if="it.status === 'warn'" />
          <CircleCloseFilled v-else-if="it.status === 'error'" />
          <InfoFilled v-else />
        </el-icon>
        <div class="diag-body">
          <div class="diag-title">{{ it.title }}
            <el-tag size="small" effect="plain" :type="it.status === 'ok' ? 'success' : it.status === 'warn' ? 'warning' : it.status === 'error' ? 'danger' : 'info'" style="margin-left: 6px">
              {{ it.status === 'ok' ? '通过' : it.status === 'warn' ? '注意' : it.status === 'error' ? '错误' : '信息' }}
            </el-tag>
          </div>
          <div class="diag-detail">{{ it.detail }}</div>
          <div class="diag-advice" v-if="it.advice">处理建议：{{ it.advice }}</div>
        </div>
      </div>
      <div v-if="!data.items.length" class="empty-tip">暂无诊断项</div>
    </div>

    <div class="card" v-if="adv">
      <div class="card-title"><el-icon><MagicStick /></el-icon>自动配对与日志高级配置<span class="sub">matching / logging 分组，保存后立即生效</span></div>
      <el-form label-position="top">
        <div class="grid grid-4">
          <el-form-item label="群自动配对阈值（0~1）">
            <el-input-number v-model="adv.group_threshold" :min="0" :max="1" :step="0.05" :precision="2" controls-position="right" style="width: 100%" />
            <div class="form-tip">达到阈值：auto_confirm_group 开启时自动确认为已绑定，否则进入候选。</div>
          </el-form-item>
          <el-form-item label="用户自动配对阈值（0~1）">
            <el-input-number v-model="adv.user_threshold" :min="0" :max="1" :step="0.05" :precision="2" controls-position="right" style="width: 100%" />
            <div class="form-tip">默认只进候选列表等人工确认（除非开启自动确认）。</div>
          </el-form-item>
          <el-form-item label="日志级别">
            <el-select v-model="adv.log_level" style="width: 100%">
              <el-option label="DEBUG（最详细）" value="DEBUG" />
              <el-option label="INFO" value="INFO" />
              <el-option label="WARNING" value="WARNING" />
              <el-option label="ERROR" value="ERROR" />
            </el-select>
          </el-form-item>
        </div>
        <div class="grid grid-3">
          <div class="switch-row">
            <div><div class="switch-name">群候选达阈值自动确认</div><div class="form-tip">绝不覆盖已确认映射</div></div>
            <el-switch v-model="adv.auto_confirm_group" />
          </div>
          <div class="switch-row">
            <div><div class="switch-name">用户候选达阈值自动确认</div><div class="form-tip">默认关闭，只进候选列表</div></div>
            <el-switch v-model="adv.auto_confirm_user" />
          </div>
          <div class="switch-row">
            <div><div class="switch-name">启用头像 dHash 比对</div><div class="form-tip">需外网访问 q.qlogo.cn / q1.qlogo.cn</div></div>
            <el-switch v-model="adv.enable_avatar_hash" />
          </div>
        </div>
        <div class="save-bar">
          <el-button type="primary" :loading="savingAdv" @click="saveAdv"><el-icon><Check /></el-icon>&nbsp;保存高级配置</el-button>
        </div>
      </el-form>
    </div>

    <div class="card">
      <div class="card-title"><el-icon><Warning /></el-icon>常见问题速查</div>
      <el-collapse>
        <el-collapse-item title="官方端没有收到普通群消息（非 @机器人）" name="1">
          <div class="faq">
            官方平台默认只会把「@机器人」的消息推给机器人。要接收群里全部消息，需要<b>群主在手机 QQ 的群机器人设置里开启「接收全部群消息」</b>，同时保证本服务「官方机器人」页的「接收并转发群全量消息」开关为开启状态。
            若平台推送了 GROUP_MESSAGE_CREATE，日志分类 <span class="mono">official</span> 会记录；若未开启全量消息，日志会给出明确提示。
          </div>
        </el-collapse-item>
        <el-collapse-item title="群消息里的 QQ 号 / 群号显示为 2 开头的虚拟 ID" name="2">
          <div class="faq">
            说明该群或用户还没有绑定真实号码。虚拟 ID 新号段为 11 位：群 20000000000+、用户 21000000000+（旧版本已分配的 2000000000+/2100000000+ 仍保留为别名）；虚拟 ID 一旦分配永久稳定，绑定真实号码后会作为别名保留。真实 QQ 号 / 群号最多 10 位（如 2345678901）可正常绑定，不再受虚拟号段限制。
            绑定方式：① 在官方群 @机器人 发送绑定指令获取身份码，在野机侧发送；② 映射管理手动绑定；③ 自动配对候选确认。
          </div>
        </el-collapse-item>
        <el-collapse-item title="官方机器人主动消息发送失败（40034100 / 11253 等）" name="3">
          <div class="faq">
            主动消息受机器人维度与单关系维度频控（未认证机器人更严格），群内主动推送默认关闭（需群主在手机 QQ 机器人设置中开启），且用户可在客户端关闭「允许主动发送」。
            优先使用被动回复：每个群/用户会维护最近官方消息的 msg_id，60 分钟窗口内群最多 5 次（机器人是群主/管理员时 50 次），单聊 4 次；超出后才会走主动消息。
          </div>
        </el-collapse-item>
        <el-collapse-item title="野机（NapCat / Lagrange）连不上" name="4">
          <div class="faq">
            正向 WebSocket：确认野机已开启正向 WS 服务端并填写正确地址（例如 ws://127.0.0.1:3001）与 token；反向 WebSocket：在面板选择反向模式，保存后把 ws://主机:端口/路径 填到野机的反向 WS 配置中；HTTP 查询模式只调用动作，不接收事件，无法用于消息采集。
            可以用 <span class="mono">tools/mock_onebot.py</span> 先模拟野机验证整条链路。
          </div>
        </el-collapse-item>
        <el-collapse-item title="掉线提示没有发出来" name="5">
          <div class="faq">
            「官方机器人掉线」场景默认通过野机发送，需要收到消息的群/用户已绑定真实群号/QQ 号；「OneBot 掉线」场景默认通过官方机器人被动回复，需要该消息的 msg_id 在 60 分钟窗口内且被动次数未用尽。两者都掉线时只能记录日志并在面板告警。可在「掉线提示」页用测试发送按钮验证文案与渠道。
          </div>
        </el-collapse-item>
      </el-collapse>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { fmtTime } from '../utils'

const configStore = useConfigStore()
const data = ref<any>(null)
const loading = ref(false)
const adv = ref<any>(null)
const savingAdv = ref(false)

function loadAdv() {
  const m = configStore.config?.matching
  const l = configStore.config?.logging
  if (!m) return
  adv.value = {
    group_threshold: m.group_threshold ?? 0.8,
    user_threshold: m.user_threshold ?? 0.8,
    auto_confirm_group: !!m.auto_confirm_group,
    auto_confirm_user: !!m.auto_confirm_user,
    enable_avatar_hash: !!m.enable_avatar_hash,
    log_level: l?.level || 'INFO',
  }
}

async function saveAdv() {
  if (!adv.value) return
  savingAdv.value = true
  try {
    const { log_level, ...matching } = adv.value
    await configStore.save({ matching, logging: { level: log_level } })
    loadAdv()
    ElMessage.success('自动配对与日志配置已保存')
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    savingAdv.value = false
  }
}

async function run() {
  loading.value = true
  try {
    data.value = await api('/diagnostics')
  } catch (e: any) {
    ElMessage.error(e?.message || '自检失败')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  run()
  try {
    await configStore.reload()
    loadAdv()
  } catch {
    // ignore
  }
})
</script>

<style scoped>
.diag-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.diag-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.diag-body {
  min-width: 0;
}
.faq {
  font-size: 13px;
  line-height: 1.8;
  color: var(--muted);
}
.faq b {
  color: var(--text);
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--panel-2);
  border: 1px solid var(--border);
}
.switch-name {
  font-size: 13px;
  font-weight: 500;
}
.save-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}
</style>
