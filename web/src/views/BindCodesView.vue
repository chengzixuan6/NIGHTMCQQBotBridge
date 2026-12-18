<template>
  <div class="page">
    <div class="grid grid-3" style="grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr)">
      <div class="card">
        <div class="card-title"><el-icon><Setting /></el-icon>绑定指令配置<span class="sub">修改后保存，立即生效</span></div>
        <el-form v-if="form" label-position="top">
          <el-form-item label="绑定指令（在官方群 @机器人 或单聊发送）">
            <el-input v-model="form.bind_command" placeholder="/绑定">
              <template #prepend>指令</template>
            </el-input>
            <div class="form-tip">默认「/绑定」：未绑定群返回<b>群身份码</b>，已绑定群返回<b>个人身份码</b>。也支持 <span class="mono">/绑定 群</span> 强制群码、<span class="mono">/绑定 我</span> 强制个人码。</div>
          </el-form-item>
          <el-form-item label="身份码有效期（秒）">
            <el-input-number v-model="form.bind_code_ttl" :min="30" :max="86400" controls-position="right" style="width: 100%" />
            <div class="form-tip">默认 900 秒（15 分钟），一次性使用，过期或撤销后失效。</div>
          </el-form-item>
          <el-form-item label="机器人回复的身份码文案">
            <el-input v-model="form.bind_reply_text" type="textarea" :autosize="{ minRows: 4, maxRows: 8 }" placeholder="可用变量：{code}、{minutes}、{place}" />
            <div class="form-tip">可用变量：<span class="mono">{code}</span> 身份码、<span class="mono">{minutes}</span> 有效期分钟数、<span class="mono">{place}</span> 发送位置（群 / 私聊）。</div>
          </el-form-item>
          <div class="switch-row">
            <div>
              <div class="switch-name">绑定成功后回执</div>
              <div class="form-tip">在官方群（或单聊）回复「绑定成功」，优先使用被动回复。</div>
            </div>
            <el-switch v-model="form.bind_success_reply" />
          </div>
          <el-form-item label="绑定成功回执文案" style="margin-top: 14px">
            <el-input v-model="form.bind_success_text" placeholder="绑定成功：{name}（{real_id}）" />
            <div class="form-tip">可用变量：<span class="mono">{name}</span> 群名/昵称、<span class="mono">{real_id}</span> 真实群号/QQ 号。</div>
          </el-form-item>

          <el-collapse style="margin-top: 6px">
            <el-collapse-item title="登录与会话安全" name="sec">
              <div class="grid grid-3">
                <el-form-item label="登录失败上限（次）">
                  <el-input-number v-model="form.login_max_failures" :min="1" :max="100" controls-position="right" style="width: 100%" />
                </el-form-item>
                <el-form-item label="统计窗口（秒）">
                  <el-input-number v-model="form.login_window_seconds" :min="10" :max="3600" controls-position="right" style="width: 100%" />
                </el-form-item>
                <el-form-item label="会话有效期（小时）">
                  <el-input-number v-model="form.session_ttl_hours" :min="1" :max="720" controls-position="right" style="width: 100%" />
                </el-form-item>
              </div>
            </el-collapse-item>
          </el-collapse>

          <div class="save-bar">
            <el-button type="primary" :loading="saving" @click="save"><el-icon><Check /></el-icon>&nbsp;保存配置</el-button>
            <el-button @click="reset">重置</el-button>
          </div>
        </el-form>
        <el-skeleton v-else :rows="6" animated />
      </div>

      <div class="card">
        <div class="card-title"><el-icon><Key /></el-icon>身份码列表
          <span class="spacer"></span>
          <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 130px" @change="() => { page = 1; load() }">
            <el-option label="有效" value="active" />
            <el-option label="已使用" value="used" />
            <el-option label="已过期" value="expired" />
            <el-option label="已撤销" value="revoked" />
          </el-select>
          <el-button @click="load"><el-icon><Refresh /></el-icon></el-button>
          <el-button type="primary" plain @click="openCreate"><el-icon><Plus /></el-icon>&nbsp;手动生成</el-button>
        </div>
        <el-table v-loading="loading" :data="rows" style="width: 100%">
          <el-table-column label="身份码" width="118">
            <template #default="{ row }">
              <div class="code-cell"><span class="mono code-text">{{ row.code }}</span>
                <el-button text size="small" @click="copy(row.code)"><el-icon><CopyDocument /></el-icon></el-button></div>
            </template>
          </el-table-column>
          <el-table-column label="类型" width="70">
            <template #default="{ row }"><el-tag size="small" effect="light" :type="row.kind === 'group' ? 'primary' : 'success'">{{ row.kind === 'group' ? '群' : '用户' }}</el-tag></template>
          </el-table-column>
          <el-table-column label="关联 openid" min-width="150">
            <template #default="{ row }"><span class="mono small ellipsis" :title="row.openid">{{ row.openid }}</span></template>
          </el-table-column>
          <el-table-column label="状态" width="84">
            <template #default="{ row }"><el-tag size="small" :type="statusTagType(row.status)" effect="light">{{ statusLabel(row.status) }}</el-tag></template>
          </el-table-column>
          <el-table-column label="有效期" width="150">
            <template #default="{ row }">
              <div class="small">{{ fmtTime(row.expires_at, false) }}</div>
              <div class="small muted" v-if="row.status === 'active'">{{ remainText(row) }}</div>
            </template>
          </el-table-column>
          <el-table-column label="使用情况" min-width="140">
            <template #default="{ row }">
              <div class="small" v-if="row.used_at">{{ fmtTime(row.used_at, false) }}</div>
              <div class="small muted ellipsis" v-if="row.used_by" :title="row.used_by">{{ row.used_by }}</div>
              <span v-if="!row.used_at" class="muted small">—</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="76" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.status === 'active'" size="small" link type="danger" @click="revoke(row)">撤销</el-button>
              <span v-else class="muted small">—</span>
            </template>
          </el-table-column>
          <template #empty><div class="empty-tip">暂无身份码。在官方群 @机器人 发送「{{ config?.security?.bind_command || '/绑定' }}」后，这里会出现待使用的身份码。</div></template>
        </el-table>
        <div class="pager">
          <el-pagination background layout="total, prev, pager, next" :total="total" v-model:current-page="page" :page-size="pageSize" @current-change="load" />
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title"><el-icon><InfoFilled /></el-icon>身份码绑定流程</div>
      <div class="flow">
        <div class="flow-step"><div class="num">1</div><div><b>获取身份码</b><div class="muted small">在官方群 @机器人 发送绑定指令（或在单聊中发送）。未绑定群 → 群身份码；已绑定群 → 个人身份码。</div></div></div>
        <div class="flow-arrow"><el-icon><Right /></el-icon></div>
        <div class="flow-step"><div class="num">2</div><div><b>在野机侧发送</b><div class="muted small">把身份码发到野机（NapCat / Lagrange）所在的同一个群（群码）或任意私聊/群（个人码）。</div></div></div>
        <div class="flow-arrow"><el-icon><Right /></el-icon></div>
        <div class="flow-step"><div class="num">3</div><div><b>自动写入映射</b><div class="muted small">服务从野机事件中拿到真实群号 / 真实 QQ 号并写入映射（source=token，status=confirmed），可选发送绑定成功回执。</div></div></div>
      </div>
    </div>

    <el-dialog v-model="createDlg.visible" title="手动生成身份码" width="480px">
      <el-form label-position="top">
        <el-form-item label="类型">
          <el-radio-group v-model="createDlg.kind">
            <el-radio-button value="group">群身份码</el-radio-button>
            <el-radio-button value="user">用户身份码</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="关联 openid" required>
          <el-input v-model="createDlg.openid" placeholder="group_openid（群码）或 member_openid / user_openid（用户码）" />
        </el-form-item>
        <el-form-item v-if="createDlg.kind === 'user'" label="openid 类型">
          <el-select v-model="createDlg.openid_type" style="width: 100%">
            <el-option label="群成员 member_openid" value="member_openid" />
            <el-option label="单聊 user_openid" value="user_openid" />
            <el-option label="未知 / 其他" value="unknown" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="createDlg.loading" @click="submitCreate">生成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { copyText, fmtTime, statusLabel, statusTagType } from '../utils'

const configStore = useConfigStore()
const form = ref<any>(null)
const saving = ref(false)
const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(15)
const statusFilter = ref('')
const loading = ref(false)
const config = ref<any>(null)
let ticker: any = null
const nowRef = ref(Date.now())

function loadForm() {
  const s = configStore.config?.security
  config.value = configStore.config
  if (!s) return
  form.value = JSON.parse(JSON.stringify(s))
}

async function reset() {
  await configStore.reload()
  loadForm()
  ElMessage.info('已重新载入配置')
}

async function save() {
  if (!form.value) return
  if (!String(form.value.bind_command || '').trim()) {
    ElMessage.warning('绑定指令不能为空')
    return
  }
  saving.value = true
  try {
    const r = await configStore.save({ security: form.value })
    loadForm()
    ElMessage.success('绑定码配置已保存' + (r.applied?.length ? '：' + r.applied.join('；') : ''))
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function load() {
  loading.value = true
  try {
    const r = await api('/bindcodes', { query: { page: page.value, page_size: pageSize.value, status: statusFilter.value } })
    rows.value = r.items || []
    total.value = r.total || 0
  } catch (e: any) {
    ElMessage.error(e?.message || '加载身份码失败')
  } finally {
    loading.value = false
  }
}

function remainText(row: any) {
  const sec = Math.max(0, Math.floor(row.expires_at - nowRef.value / 1000))
  if (sec <= 0) return '已过期'
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `剩余 ${m} 分 ${s} 秒`
}

async function revoke(row: any) {
  try {
    await ElMessageBox.confirm(`确定要撤销身份码 ${row.code} 吗？撤销后该码立即失效。`, '撤销身份码', { type: 'warning', confirmButtonText: '撤销', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/bindcodes/revoke', { method: 'POST', body: { id: row.id } })
    ElMessage.success('已撤销')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '撤销失败')
  }
}

const createDlg = reactive({ visible: false, loading: false, kind: 'group', openid: '', openid_type: 'member_openid' })
function openCreate() {
  createDlg.kind = 'group'
  createDlg.openid = ''
  createDlg.openid_type = 'member_openid'
  createDlg.visible = true
}
async function submitCreate() {
  if (!createDlg.openid.trim()) { ElMessage.warning('请填写关联 openid'); return }
  createDlg.loading = true
  try {
    const r = await api('/bindcodes/create', { method: 'POST', body: { kind: createDlg.kind, openid: createDlg.openid.trim(), openid_type: createDlg.openid_type } })
    ElMessage.success(`已生成身份码：${r.item.code}`)
    createDlg.visible = false
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '生成失败')
  } finally {
    createDlg.loading = false
  }
}

async function copy(text: string) {
  const ok = await copyText(text)
  ok ? ElMessage.success('已复制') : ElMessage.warning('复制失败')
}

onMounted(async () => {
  await configStore.reload()
  loadForm()
  await load()
  ticker = setInterval(() => { nowRef.value = Date.now() }, 1000)
})
</script>

<style scoped>
.code-cell {
  display: flex;
  align-items: center;
  gap: 0;
}
.code-text {
  font-weight: 600;
  letter-spacing: 0.4px;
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
.save-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.flow {
  display: flex;
  align-items: stretch;
  gap: 10px;
}
.flow-step {
  flex: 1;
  display: flex;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
}
.flow-step .num {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--el-color-primary);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.flow-arrow {
  display: flex;
  align-items: center;
  color: var(--muted);
}
@media (max-width: 1200px) {
  .flow {
    flex-direction: column;
  }
  .flow-arrow {
    transform: rotate(90deg);
    justify-content: center;
  }
}
</style>
