<template>
  <div class="page" v-loading="loading">
    <div class="grid grid-2">
      <div class="card">
        <div class="card-title"><el-icon><Monitor /></el-icon>系统信息<span class="spacer"></span><el-button size="small" @click="load"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button></div>
        <div class="kv" v-for="item in infoRows" :key="item.label">
          <span>{{ item.label }}</span><b :class="{ mono: item.mono }">{{ item.value }}</b>
        </div>
      </div>

      <div class="card">
        <div class="card-title"><el-icon><Operation /></el-icon>操作</div>
        <div class="op-grid">
          <div class="op-item">
            <div><b>下载服务日志</b><div class="form-tip">logs/app.log（轮转后的当前日志文件，已脱敏）</div></div>
            <el-button size="small" @click="downloadLogs"><el-icon><Download /></el-icon>&nbsp;下载</el-button>
          </div>
          <div class="op-item">
            <div><b>修改管理员密码</b><div class="form-tip">修改后所有会话失效，需要重新登录</div></div>
            <el-button size="small" @click="openPwd"><el-icon><Key /></el-icon>&nbsp;修改密码</el-button>
          </div>
          <div class="op-item">
            <div><b>重启服务</b><div class="form-tip">重启后台进程（配置、映射、数据库都会保留）；页面稍后会自动重新连接</div></div>
            <el-button size="small" type="warning" plain @click="restart"><el-icon><RefreshRight /></el-icon>&nbsp;重启服务</el-button>
          </div>
          <div class="op-item">
            <div><b>退出登录</b><div class="form-tip">清除当前浏览器会话 Cookie</div></div>
            <el-button size="small" type="danger" plain @click="logout"><el-icon><SwitchButton /></el-icon>&nbsp;退出</el-button>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title"><el-icon><Coin /></el-icon>数据库备份与恢复
        <span class="spacer"></span>
        <el-button type="primary" :loading="backupLoading" @click="createBackup"><el-icon><Plus /></el-icon>&nbsp;立即备份</el-button>
        <el-button @click="pickFile"><el-icon><Upload /></el-icon>&nbsp;从文件恢复</el-button>
      </div>
      <el-alert type="warning" :closable="false" show-icon style="margin-bottom: 12px"
        title="恢复会覆盖当前数据库（配置、映射、虚拟 ID、消息 ID 映射、日志索引等）"
        description="恢复前系统会自动把当前数据库备份为 pre-restore-时间戳.db；恢复完成后建议执行「重启服务」让所有内存缓存与连接状态重新加载。" />
      <el-table :data="info?.backups || []" size="small" style="width: 100%">
        <el-table-column label="备份文件" prop="name" min-width="220">
          <template #default="{ row }"><span class="mono small">{{ row.name }}</span></template>
        </el-table-column>
        <el-table-column label="大小" width="110">
          <template #default="{ row }">{{ fmtBytes(row.size) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="downloadBackup(row.name)">下载</el-button>
            <el-button size="small" link type="warning" @click="restoreFromBackup(row.name)">恢复此备份</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="empty-tip">暂无备份。点击「立即备份」使用 SQLite 在线备份 API 生成一份完整备份（同时保存 config.json 副本）。</div></template>
      </el-table>
      <div class="form-tip" style="margin-top: 10px">配置文件：<span class="mono">{{ info?.config_file || 'data/config.json' }}</span>；数据库：<span class="mono">{{ info?.db_file || 'data/app.db' }}</span></div>
      <input ref="fileInput" type="file" accept=".db,.sqlite,.sqlite3" style="display: none" @change="onFilePicked" />
    </div>

    <!-- 在线更新 -->
    <div class="card">
      <div class="card-title">
        <el-icon><Upload /></el-icon>在线更新
        <span class="sub">当前版本 v{{ info?.version || '—' }} · 上传更新包或填写下载链接后自动备份、安装依赖并重启生效</span>
        <span class="spacer"></span>
        <el-tag :type="updCfg.enabled ? 'success' : 'info'" effect="light" round>{{ updCfg.enabled ? '更新已启用' : '更新已关闭' }}</el-tag>
      </div>
      <el-alert v-if="!updCfg.enabled" type="warning" :closable="false" show-icon style="margin-bottom: 12px"
        title="在线更新当前已关闭" description="请在下方更新设置中开启「启用在线更新」并保存后再使用更新功能。" />

      <el-form label-position="top">
        <div class="grid grid-2">
          <el-form-item label="更新清单（manifest）链接">
            <el-input v-model="updCfg.manifest_url" placeholder="https://example.com/qqbridge/latest.json" clearable>
              <template #append>
                <el-button :loading="updChecking" :disabled="!updCfg.enabled" @click="checkUpdate">检查更新</el-button>
              </template>
            </el-input>
            <div class="form-tip">清单 JSON 示例：{"version":"1.1.0","url":"qqbridge-1.1.0.zip","sha256":"…","notes":"更新说明"}；url 可以是相对清单地址的相对路径。</div>
          </el-form-item>
          <el-form-item label="更新设置">
            <div class="upd-cfg-grid">
              <div class="upd-cfg-item"><span>启用在线更新</span><el-switch v-model="updCfg.enabled" /></div>
              <div class="upd-cfg-item"><span>更新前自动备份</span><el-switch v-model="updCfg.backup_before_update" /></div>
              <div class="upd-cfg-item"><span>自动安装 requirements.txt 依赖</span><el-switch v-model="updCfg.install_requirements" /></div>
              <div class="upd-cfg-item"><span>保留备份数</span><el-input-number v-model="updCfg.keep_backups" :min="1" :max="20" size="small" controls-position="right" style="width: 96px" /></div>
              <div class="upd-cfg-item"><span>下载超时（秒）</span><el-input-number v-model="updCfg.timeout" :min="5" :max="600" size="small" controls-position="right" style="width: 96px" /></div>
              <div class="upd-cfg-item"><span>更新包大小上限（MB）</span><el-input-number v-model="updCfg.max_size_mb" :min="1" :max="2048" size="small" controls-position="right" style="width: 96px" /></div>
            </div>
          </el-form-item>
        </div>
      </el-form>
      <div class="toolbar" style="margin-top: -4px">
        <el-button :loading="updSavingCfg" @click="saveUpdateCfg"><el-icon><Check /></el-icon>&nbsp;保存更新设置</el-button>
      </div>

      <el-alert v-if="updateCheck" :type="updateCheck.has_update ? 'success' : 'info'" :closable="false" show-icon style="margin-top: 14px"
        :title="updateCheck.has_update ? `发现新版本 v${updateCheck.latest_version}（当前 v${updateCheck.current_version}）` : `当前已是最新版本 v${updateCheck.current_version}`"
        :description="updCheckDesc" />
      <div v-if="updateCheck && updateCheck.has_update" class="toolbar" style="margin-top: 10px">
        <el-button type="primary" :loading="updInstalling" :disabled="!updCfg.enabled" @click="installFromManifest">
          <el-icon><Download /></el-icon>&nbsp;立即更新到 v{{ updateCheck.latest_version }}
        </el-button>
        <span class="small muted">来源：<span class="mono">{{ updateCheck.url }}</span></span>
      </div>

      <div class="grid grid-2" style="margin-top: 14px">
        <div class="upd-panel">
          <div class="upd-title"><el-icon><Link /></el-icon>通过链接安装更新包</div>
          <el-input v-model="updPkgUrl" placeholder="https://.../qqbridge-1.1.0.zip" clearable :disabled="!updCfg.enabled" />
          <el-input v-model="updPkgSha" placeholder="SHA-256（可选，建议填写）" clearable style="margin-top: 8px" :disabled="!updCfg.enabled" />
          <el-button type="primary" plain :loading="updInstalling" :disabled="!updCfg.enabled" style="margin-top: 10px" @click="installFromUrl">
            <el-icon><Download /></el-icon>&nbsp;下载并安装更新
          </el-button>
          <div class="form-tip" style="margin-top: 8px">支持 http/https 直链；下载完成后自动校验 zip 结构、备份当前版本、覆盖 app/ 与 web/dist/、按需安装依赖并重启。</div>
        </div>
        <div class="upd-panel">
          <div class="upd-title"><el-icon><Upload /></el-icon>上传更新包（.zip）</div>
          <input ref="updFileInput" type="file" accept=".zip,application/zip" style="display: none" @change="onUpdateFilePicked" />
          <div class="toolbar">
            <el-button :disabled="!updCfg.enabled" @click="pickUpdateFile"><el-icon><FolderOpened /></el-icon>&nbsp;选择更新包…</el-button>
            <span class="small muted ellipsis" style="max-width: 210px" :title="updFile ? updFile.name : ''">{{ updFile ? `${updFile.name}（${fmtBytes(updFile.size)}）` : '尚未选择文件' }}</span>
          </div>
          <el-input v-model="updUploadSha" placeholder="SHA-256（可选）" clearable style="margin-top: 8px" :disabled="!updCfg.enabled" />
          <el-button type="primary" plain :loading="updInstalling" :disabled="!updCfg.enabled || !updFile" style="margin-top: 10px" @click="uploadUpdate">
            <el-icon><Upload /></el-icon>&nbsp;上传并安装更新
          </el-button>
          <div class="form-tip" style="margin-top: 8px">更新包应包含 app/ 与 web/dist/（可打包项目根目录内容，或单层顶层文件夹）。data/、logs/、.venv/、web/src/ 永远不会被覆盖。</div>
        </div>
      </div>

      <div v-if="updResult" style="margin-top: 14px">
        <el-alert :type="updResult.ok ? 'success' : 'error'" :closable="false" show-icon
          :title="updResult.ok ? (updResult.restart_scheduled ? '更新已安装，服务正在重启…' : '更新已安装（尚未重启）') : '更新失败'"
          :description="updResult.message || ''" />
        <pre v-if="updResult.ok" class="code-block" style="margin-top: 8px">{{ prettyJson({ from_version: updResult.from_version, to_version: updResult.to_version, files_installed: updResult.files_installed, skipped: updResult.skipped, backup: updResult.backup, requirements_changed: updResult.requirements_changed, requirements_installed: updResult.requirements_installed, requirements_log_tail: (updResult.requirements_log || '').slice(-1200) }) }}</pre>
      </div>

      <el-divider content-position="left">更新记录与回滚</el-divider>
      <div class="upd-table-wrap">
        <el-table :data="updHistory" size="small" style="min-width: 900px">
        <el-table-column label="时间" width="150"><template #default="{ row }"><span class="small mono">{{ fmtTime(row.ts) }}</span></template></el-table-column>
        <el-table-column label="操作" width="76">
          <template #default="{ row }"><el-tag size="small" :type="row.action === 'rollback' ? 'warning' : 'success'" effect="light">{{ row.action === 'rollback' ? '回滚' : '更新' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="版本变化" min-width="128"><template #default="{ row }"><span class="mono small">v{{ row.from_version || '?' }} → v{{ row.to_version || '?' }}</span></template></el-table-column>
        <el-table-column label="来源" width="78"><template #default="{ row }"><span class="small">{{ updSourceLabel(row.source) }}</span></template></el-table-column>
        <el-table-column label="更新包 / 更新前备份" min-width="210">
          <template #default="{ row }">
            <div class="mono small ellipsis" :title="row.package">{{ row.package || '—' }}</div>
            <div class="mono small muted ellipsis" :title="row.backup">{{ row.backup ? '备份：' + row.backup : '无备份' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="依赖" width="106">
          <template #default="{ row }"><span class="small muted">{{ row.requirements_changed ? (row.requirements_installed ? '已安装' : '有变化/未装') : '无变化' }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.backup" size="small" link type="warning" :disabled="!updCfg.enabled || updInstalling" @click="rollbackTo(row.backup)">回滚到此前版本</el-button>
            <span v-else class="muted small">—</span>
          </template>
        </el-table-column>
          <template #empty><div class="empty-tip">暂无更新记录。安装更新后这里会显示版本变化与备份，可随时回滚。</div></template>
        </el-table>
      </div>
      <div v-if="(info?.backups || []).length" class="form-tip" style="margin-top: 8px; word-break: break-all">
        可用更新前备份：<span v-for="b in info.backups" :key="b.name" class="mono" style="margin-right: 10px">{{ b.name }}（{{ fmtBytes(b.size) }}）</span>
      </div>
    </div>

    <!-- 修改密码 -->
    <el-dialog v-model="pwdDlg.visible" title="修改管理员密码" width="440px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="原密码"><el-input v-model="pwdDlg.old" type="password" show-password /></el-form-item>
        <el-form-item label="新密码（至少 6 位）"><el-input v-model="pwdDlg.new1" type="password" show-password /></el-form-item>
        <el-form-item label="确认新密码"><el-input v-model="pwdDlg.new2" type="password" show-password /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="pwdDlg.loading" @click="submitPwd">确认修改</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, getCsrfToken } from '../api'
import { useAuthStore } from '../stores/auth'
import { useStatusStore } from '../stores/status'
import { fmtBytes, fmtDuration, fmtTime, prettyJson } from '../utils'

const auth = useAuthStore()
const statusStore = useStatusStore()
const router = useRouter()
const info = ref<any>(null)
const loading = ref(false)
const backupLoading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

// ---------------- 在线更新 ----------------
const updCfg = reactive({
  enabled: true,
  manifest_url: '',
  timeout: 60,
  max_size_mb: 200,
  backup_before_update: true,
  install_requirements: true,
  keep_backups: 5,
})
const updChecking = ref(false)
const updInstalling = ref(false)
const updSavingCfg = ref(false)
const updateCheck = ref<any>(null)
const updPkgUrl = ref('')
const updPkgSha = ref('')
const updFile = ref<File | null>(null)
const updFileInput = ref<HTMLInputElement | null>(null)
const updUploadSha = ref('')
const updResult = ref<any>(null)
const updHistory = ref<any[]>([])

const updCheckDesc = computed(() => {
  const c = updateCheck.value
  if (!c) return ''
  const parts: string[] = []
  if (c.notes) parts.push('更新说明：' + c.notes)
  if (c.published_at) parts.push('发布时间：' + c.published_at)
  parts.push('SHA-256：' + (c.sha256 || '清单未提供（不校验）'))
  return parts.join('\n')
})

function updSourceLabel(s?: string) {
  return s === 'upload' ? '上传' : s === 'url' ? '链接' : s === 'manifest' ? '清单' : s === 'rollback' ? '回滚' : s || '—'
}

async function loadUpdateInfo() {
  try {
    const r = await api('/system/update/info')
    updHistory.value = r.history || []
    const c = r.config || {}
    updCfg.enabled = !!c.enabled
    updCfg.manifest_url = c.manifest_url || ''
    updCfg.timeout = c.timeout ?? 60
    updCfg.max_size_mb = c.max_size_mb ?? 200
    updCfg.backup_before_update = !!c.backup_before_update
    updCfg.install_requirements = !!c.install_requirements
    updCfg.keep_backups = c.keep_backups ?? 5
  } catch {
    // 忽略：旧版本后端可能没有该接口
  }
}

async function saveUpdateCfg() {
  updSavingCfg.value = true
  try {
    await api('/config', { method: 'PUT', body: { patch: { update: { ...updCfg } } } })
    ElMessage.success('更新设置已保存')
    await loadUpdateInfo()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    updSavingCfg.value = false
  }
}

async function checkUpdate() {
  if (!updCfg.manifest_url.trim()) {
    ElMessage.warning('请先填写更新清单（manifest）链接')
    return
  }
  updChecking.value = true
  updateCheck.value = null
  try {
    const r = await api('/system/update/check', { method: 'POST', body: { url: updCfg.manifest_url.trim() } })
    updateCheck.value = r
    if (r.has_update) {
      updPkgUrl.value = r.url || ''
      updPkgSha.value = r.sha256 || ''
      ElMessage.success(`发现新版本 v${r.latest_version}（当前 v${r.current_version}）`)
    } else {
      ElMessage.info(`当前已是最新版本 v${r.current_version}`)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '检查更新失败')
  } finally {
    updChecking.value = false
  }
}

async function handleUpdateResponse(r: any) {
  updResult.value = r
  if (r.ok) {
    ElMessage.success(r.restart_scheduled ? '更新已安装，服务正在重启…' : '更新已安装，请重启服务后生效')
    if (r.restart_scheduled) {
      await waitForRestart(2500)
    } else {
      await load()
      await loadUpdateInfo()
    }
  } else {
    ElMessage.error(r.message || '更新失败')
  }
}

async function installFromManifest() {
  const c = updateCheck.value
  if (!c) return
  try {
    await ElMessageBox.confirm(
      `将下载并安装更新包：\n  v${c.current_version} → v${c.latest_version}\n  来源：${c.url}\n  SHA-256：${c.sha256 || '未提供（不校验）'}\n\n安装前会自动备份当前版本（app/、web/dist/、tools/、tests/ 等），data/ 与 logs/ 不会被覆盖；安装后服务会自动重启。`,
      '确认安装更新', { type: 'warning', confirmButtonText: '立即更新', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  updInstalling.value = true
  updResult.value = null
  try {
    const r = await api('/system/update/install_from_manifest', { method: 'POST', body: { url: updCfg.manifest_url.trim(), sha256: c.sha256 || '', restart: true } })
    await handleUpdateResponse(r)
  } catch (e: any) {
    updResult.value = { ok: false, message: e?.message || '更新失败' }
    ElMessage.error(e?.message || '更新失败')
  } finally {
    updInstalling.value = false
  }
}

async function installFromUrl() {
  const url = updPkgUrl.value.trim()
  if (!url) {
    ElMessage.warning('请填写更新包（zip）下载链接')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将下载并安装更新包：\n  ${url}\n  SHA-256：${updPkgSha.value.trim() || '未提供（不校验）'}\n\n安装前会自动备份当前版本，data/ 与 logs/ 不会被覆盖；安装后服务会自动重启。`,
      '确认从链接安装更新', { type: 'warning', confirmButtonText: '下载并安装', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  updInstalling.value = true
  updResult.value = null
  try {
    const r = await api('/system/update/install_from_url', { method: 'POST', body: { url, sha256: updPkgSha.value.trim(), restart: true } })
    await handleUpdateResponse(r)
  } catch (e: any) {
    updResult.value = { ok: false, message: e?.message || '更新失败' }
    ElMessage.error(e?.message || '更新失败')
  } finally {
    updInstalling.value = false
  }
}

function pickUpdateFile() {
  if (updFileInput.value) {
    updFileInput.value.value = ''
    updFileInput.value.click()
  }
}

function onUpdateFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const f = input.files && input.files[0]
  if (!f) return
  if (!/\.zip$/i.test(f.name)) {
    ElMessage.warning('更新包必须是 .zip 文件')
    return
  }
  updFile.value = f
  updResult.value = null
}

async function uploadUpdate() {
  if (!updFile.value) {
    ElMessage.warning('请先选择更新包文件')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将上传并安装更新包：\n  ${updFile.value.name}（${fmtBytes(updFile.value.size)}）\n\n安装前会自动备份当前版本，data/ 与 logs/ 不会被覆盖；安装后服务会自动重启。`,
      '确认上传并安装更新', { type: 'warning', confirmButtonText: '上传并安装', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  updInstalling.value = true
  updResult.value = null
  try {
    const fd = new FormData()
    fd.append('file', updFile.value)
    fd.append('sha256', updUploadSha.value.trim())
    fd.append('restart', 'true')
    const resp = await fetch('/api/system/update/upload', {
      method: 'POST',
      headers: { 'X-CSRF-Token': getCsrfToken() },
      credentials: 'same-origin',
      body: fd,
    })
    const text = await resp.text()
    let data: any = null
    try { data = text ? JSON.parse(text) : null } catch { data = null }
    if (!resp.ok) {
      const msg = data?.error?.message || data?.message || `上传更新失败（HTTP ${resp.status}）`
      updResult.value = { ok: false, message: msg }
      ElMessage.error(msg)
      return
    }
    updFile.value = null
    updUploadSha.value = ''
    await handleUpdateResponse(data)
  } catch (e: any) {
    updResult.value = { ok: false, message: e?.message || '上传更新失败' }
    ElMessage.error(e?.message || '上传更新失败')
  } finally {
    updInstalling.value = false
  }
}

async function rollbackTo(backupName: string) {
  try {
    await ElMessageBox.confirm(
      `确定要从更新前备份「${backupName}」回滚吗？\n\n将把 app/、web/dist/、tools/、tests/ 与根目录脚本恢复到更新前的版本（data/、logs/ 不受影响），完成后服务会自动重启。`,
      '确认回滚', { type: 'warning', confirmButtonText: '回滚', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  updInstalling.value = true
  updResult.value = null
  try {
    const r = await api('/system/update/rollback', { method: 'POST', body: { backup: backupName, restart: true } })
    await handleUpdateResponse(r)
  } catch (e: any) {
    updResult.value = { ok: false, message: e?.message || '回滚失败' }
    ElMessage.error(e?.message || '回滚失败')
  } finally {
    updInstalling.value = false
  }
}

async function waitForRestart(initialDelay = 2500) {
  ElMessage.info('服务正在重启，等待恢复…')
  statusStore.disconnect()
  await new Promise((r) => setTimeout(r, initialDelay))
  let state: any = null
  for (let i = 0; i < 50; i++) {
    try {
      const resp = await fetch('/api/auth/state', { credentials: 'same-origin', cache: 'no-store' })
      if (resp.ok) {
        state = await resp.json()
        break
      }
    } catch {
      // 还在重启
    }
    await new Promise((r) => setTimeout(r, 1500))
  }
  if (!state) {
    ElMessage.error('等待服务恢复超时，请检查启动脚本窗口或 logs/app.log')
    return
  }
  if (state.authenticated) {
    ElMessage.success('服务已恢复，正在刷新页面…')
    setTimeout(() => window.location.reload(), 700)
  } else {
    auth.authenticated = false
    ElMessage.info('服务已重启完成，请重新登录')
    setTimeout(() => router.push('/login'), 700)
  }
}

const infoRows = computed(() => {
  const i = info.value || {}
  return [
    { label: '版本', value: `NIGHTMCQQBotBridge v${i.version || '—'}` },
    { label: 'Python', value: i.python || '—', mono: true },
    { label: '运行平台', value: i.platform || '—' },
    { label: '项目根目录', value: i.root || '—', mono: true },
    { label: '数据目录', value: i.data_dir || '—', mono: true },
    { label: '日志目录', value: i.logs_dir || '—', mono: true },
    { label: '数据库大小', value: fmtBytes(i.db_size) },
    { label: '数据目录总大小', value: fmtBytes(i.data_size) },
    { label: '日志目录总大小', value: fmtBytes(i.log_size) },
    { label: '运行时长', value: fmtDuration(i.uptime) },
    { label: '面板监听', value: `${i.host || '127.0.0.1'}:${i.port || 18765}`, mono: true },
  ]
})

async function load() {
  loading.value = true
  try {
    info.value = await api('/system/info')
  } catch (e: any) {
    ElMessage.error(e?.message || '加载系统信息失败')
  } finally {
    loading.value = false
  }
}

async function createBackup() {
  backupLoading.value = true
  try {
    const r = await api('/system/backup', { method: 'POST' })
    ElMessage.success(`备份已创建：${r.name}`)
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '备份失败')
  } finally {
    backupLoading.value = false
  }
}

function downloadBackup(name: string) {
  const a = document.createElement('a')
  a.href = '/api/system/backup/download?name=' + encodeURIComponent(name)
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}

function downloadLogs() {
  const a = document.createElement('a')
  a.href = '/api/system/logs/download'
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}

async function restoreFromBackup(name: string) {
  try {
    await ElMessageBox.confirm(`确定要用备份「${name}」覆盖当前数据库吗？\n\n恢复前会自动备份当前数据库。恢复完成后建议重启服务。`, '恢复数据库', { type: 'warning', confirmButtonText: '恢复', cancelButtonText: '取消' })
  } catch {
    return
  }
  await doRestore({ name })
}

function pickFile() {
  if (fileInput.value) {
    fileInput.value.value = ''
    fileInput.value.click()
  }
}

async function onFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files && input.files[0]
  if (!file) return
  try {
    await ElMessageBox.confirm(`确定要用上传的文件「${file.name}」覆盖当前数据库吗？\n\n恢复前会自动备份当前数据库。`, '从文件恢复数据库', { type: 'warning', confirmButtonText: '恢复', cancelButtonText: '取消' })
  } catch {
    return
  }
  const fd = new FormData()
  fd.append('file', file)
  await doRestore(fd)
}

async function doRestore(body: any) {
  try {
    const isForm = body instanceof FormData
    const resp = await fetch('/api/system/restore', {
      method: 'POST',
      headers: isForm ? { 'X-CSRF-Token': getCsrfToken() } : { 'Content-Type': 'application/json', 'X-CSRF-Token': getCsrfToken() },
      credentials: 'same-origin',
      body: isForm ? body : JSON.stringify(body),
    })
    const text = await resp.text()
    let data: any = null
    try { data = text ? JSON.parse(text) : null } catch { data = null }
    if (!resp.ok) throw new Error(data?.error?.message || data?.message || `恢复失败（HTTP ${resp.status}）`)
    ElMessage.success(data?.message || '恢复完成，请重启服务')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '恢复失败')
  }
}

async function restart() {
  try {
    await ElMessageBox.confirm('确定要重启 NIGHTMCQQBotBridge 服务吗？正在处理的连接会短暂中断，通常几秒内恢复。', '重启服务', { type: 'warning', confirmButtonText: '重启', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/system/restart', { method: 'POST' })
    await waitForRestart(2500)
  } catch (e: any) {
    ElMessage.error(e?.message || '重启失败')
  }
}

async function logout() {
  await auth.logout()
  statusStore.disconnect()
  router.push('/login')
}

const pwdDlg = reactive({ visible: false, loading: false, old: '', new1: '', new2: '' })
function openPwd() {
  pwdDlg.old = ''
  pwdDlg.new1 = ''
  pwdDlg.new2 = ''
  pwdDlg.visible = true
}
async function submitPwd() {
  if (!pwdDlg.old) { ElMessage.warning('请输入原密码'); return }
  if (pwdDlg.new1.length < 6) { ElMessage.warning('新密码至少 6 位'); return }
  if (pwdDlg.new1 !== pwdDlg.new2) { ElMessage.warning('两次输入的新密码不一致'); return }
  pwdDlg.loading = true
  try {
    await api('/auth/password', { method: 'POST', body: { old_password: pwdDlg.old, new_password: pwdDlg.new1 } })
    pwdDlg.visible = false
    ElMessage.success('密码已修改，请重新登录')
    auth.authenticated = false
    statusStore.disconnect()
    setTimeout(() => router.push('/login'), 600)
  } catch (e: any) {
    ElMessage.error(e?.message || '修改失败')
  } finally {
    pwdDlg.loading = false
  }
}

onMounted(() => {
  load()
  loadUpdateInfo()
})
</script>

<style scoped>
.kv {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--border);
  font-size: 13px;
  min-width: 0;
}
.kv span {
  color: var(--muted);
  white-space: nowrap;
}
.kv b {
  font-weight: 500;
  text-align: right;
  word-break: break-all;
}
.op-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.op-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  font-size: 13px;
}
.upd-cfg-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  width: 100%;
}
.upd-cfg-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  font-size: 12.5px;
}
.upd-table-wrap {
  width: 100%;
  overflow-x: auto;
}
.upd-panel {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  padding: 14px 16px;
  min-width: 0;
}
.upd-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 13.5px;
  margin-bottom: 10px;
}
@media (max-width: 900px) {
  .upd-cfg-grid {
    grid-template-columns: 1fr;
  }
}
</style>
