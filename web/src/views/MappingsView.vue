<template>
  <div class="page">
    <div class="card">
      <div class="card-title">
        <el-icon><Collection /></el-icon>映射管理
        <span class="sub">真实群号 / 真实 QQ 号的唯一来源：人工绑定、身份码绑定、自动配对（候选）</span>
        <span class="spacer"></span>
        <el-button :loading="scanning" @click="doScan"><el-icon><Refresh /></el-icon>&nbsp;从野机拉取并扫描（候选）</el-button>
        <el-button type="primary" :loading="autoMatching" @click="autoMatchAll"><el-icon><MagicStick /></el-icon>&nbsp;一键自动配对所有人</el-button>
      </div>

      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <!-- ============ 群映射 ============ -->
        <el-tab-pane name="group">
          <template #label>群映射 <el-badge :value="tabCounts.group" :hidden="!tabCounts.group" type="info" class="tab-badge" /></template>
          <div class="toolbar" style="margin-bottom: 12px">
            <el-input v-model="gq" placeholder="搜索群名 / openid / 真实群号" clearable style="width: 240px" :prefix-icon="Search" />
            <el-select v-model="gStatus" placeholder="全部状态" clearable style="width: 140px">
              <el-option label="已确认" value="confirmed" />
              <el-option label="候选" value="candidate" />
              <el-option label="虚拟（未绑定）" value="virtual" />
            </el-select>
            <el-select v-model="gSort" style="width: 150px">
              <el-option label="按最近更新" value="updated_at" />
              <el-option label="按创建时间" value="created_at" />
              <el-option label="按置信度" value="confidence" />
              <el-option label="按群号" value="group_id" />
              <el-option label="按群名" value="group_name" />
            </el-select>
            <el-button @click="toggleOrder"><el-icon><Sort /></el-icon>&nbsp;{{ gOrder === 'desc' ? '降序' : '升序' }}</el-button>
            <el-button @click="loadGroups"><el-icon><Refresh /></el-icon></el-button>
            <div style="flex: 1"></div>
            <el-button @click="openGroupBind()"><el-icon><Plus /></el-icon>&nbsp;手动绑定群</el-button>
            <el-button @click="exportCsv('group')"><el-icon><Download /></el-icon>&nbsp;导出 CSV</el-button>
            <el-button @click="pickImport('group')"><el-icon><Upload /></el-icon>&nbsp;导入 CSV</el-button>
          </div>

          <div v-if="gSelection.length" class="batch-bar">
            <span>已选择 <b>{{ gSelection.length }}</b> 项</span>
            <el-button size="small" type="success" plain @click="batch('group', 'confirm')">批量确认候选</el-button>
            <el-button size="small" type="warning" plain @click="batch('group', 'reject')">批量拒绝候选</el-button>
            <el-button size="small" type="danger" plain @click="batch('group', 'unbind')">批量解绑</el-button>
          </div>

          <el-table v-loading="gLoading" :data="gRows" @selection-change="(v: any) => (gSelection = v)" row-key="id" style="width: 100%">
            <el-table-column type="selection" width="42" />
            <el-table-column label="官方群 openid" min-width="190">
              <template #default="{ row }">
                <div class="cell-mono"><span class="mono ellipsis" :title="row.group_openid">{{ row.group_openid }}</span>
                  <el-button text size="small" @click="copy(row.group_openid)"><el-icon><CopyDocument /></el-icon></el-button></div>
              </template>
            </el-table-column>
            <el-table-column label="群号（真实 / 虚拟）" min-width="150">
              <template #default="{ row }">
                <div class="id-cell">
                  <span class="mono">{{ row.group_id || row.virtual_id }}</span>
                  <el-tag :type="statusTagType(row.status)" size="small" effect="light">{{ statusLabel(row.status) }}</el-tag>
                </div>
                <div class="small muted" v-if="row.group_id && row.virtual_id">虚拟别名：{{ row.virtual_id }}</div>
              </template>
            </el-table-column>
            <el-table-column label="群名" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.group_name || row.meta?.official?.group_name || row.meta?.wild?.group_name || '—' }}</template>
            </el-table-column>
            <el-table-column label="来源" width="78">
              <template #default="{ row }"><el-tag size="small" effect="plain" type="info">{{ sourceLabel(row.source) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="置信度" width="96">
              <template #default="{ row }">
                <span v-if="row.confidence > 0" class="small">{{ Math.round(row.confidence * 100) }}%</span>
                <span v-else class="muted small">—</span>
              </template>
            </el-table-column>
            <el-table-column label="人数" width="64" align="center">
              <template #default="{ row }">{{ row.member_count || row.meta?.official?.member_count || row.meta?.wild?.member_count || '—' }}</template>
            </el-table-column>
            <el-table-column label="最近更新" width="128">
              <template #default="{ row }"><span class="small muted">{{ fmtTime(row.updated_at, false) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="180" fixed="right">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="openGroupBind(row)">{{ row.group_id ? '改绑' : '绑定' }}</el-button>
                <el-button v-if="row.status === 'candidate'" size="small" link type="success" @click="confirmCand('group', row)">确认</el-button>
                <el-button v-if="row.status === 'candidate'" size="small" link type="warning" @click="rejectCand('group', row)">拒绝</el-button>
                <el-button v-if="row.status === 'confirmed'" size="small" link type="danger" @click="unbindGroup(row)">解绑</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div class="empty-tip">暂无群映射记录。在官方群 @机器人 发送「{{ bindCommand }}」获取身份码即可绑定，或点击「手动绑定群」。</div>
            </template>
          </el-table>
          <div class="pager">
            <el-pagination background layout="total, sizes, prev, pager, next" :total="gTotal" v-model:current-page="gPage" v-model:page-size="gPageSize"
              :page-sizes="[10, 20, 50, 100]" @current-change="loadGroups" @size-change="() => { gPage = 1; loadGroups() }" />
          </div>
        </el-tab-pane>

        <!-- ============ 用户映射 ============ -->
        <el-tab-pane name="user">
          <template #label>用户映射 <el-badge :value="tabCounts.user" :hidden="!tabCounts.user" type="info" class="tab-badge" /></template>
          <div class="toolbar" style="margin-bottom: 12px">
            <el-input v-model="uq" placeholder="搜索昵称 / 群名片 / openid / QQ 号" clearable style="width: 240px" :prefix-icon="Search" />
            <el-select v-model="uStatus" placeholder="全部状态" clearable style="width: 140px">
              <el-option label="已确认" value="confirmed" />
              <el-option label="候选" value="candidate" />
              <el-option label="虚拟（未绑定）" value="virtual" />
            </el-select>
            <el-select v-model="uSort" style="width: 150px">
              <el-option label="按最近活跃" value="last_seen_at" />
              <el-option label="按创建时间" value="created_at" />
              <el-option label="按置信度" value="confidence" />
              <el-option label="按 QQ 号" value="qq_id" />
              <el-option label="按昵称" value="nickname" />
            </el-select>
            <el-button @click="toggleUserOrder"><el-icon><Sort /></el-icon>&nbsp;{{ uOrder === 'desc' ? '降序' : '升序' }}</el-button>
            <el-button @click="loadUsers"><el-icon><Refresh /></el-icon></el-button>
            <div style="flex: 1"></div>
            <el-button @click="openUserBind()"><el-icon><Plus /></el-icon>&nbsp;手动绑定用户</el-button>
            <el-button @click="exportCsv('user')"><el-icon><Download /></el-icon>&nbsp;导出 CSV</el-button>
            <el-button @click="pickImport('user')"><el-icon><Upload /></el-icon>&nbsp;导入 CSV</el-button>
          </div>

          <div v-if="uSelection.length" class="batch-bar">
            <span>已选择 <b>{{ uSelection.length }}</b> 项</span>
            <el-button size="small" type="success" plain @click="batch('user', 'confirm')">批量确认候选</el-button>
            <el-button size="small" type="warning" plain @click="batch('user', 'reject')">批量拒绝候选</el-button>
            <el-button size="small" type="danger" plain @click="batch('user', 'unbind')">批量解绑</el-button>
          </div>

          <el-table v-loading="uLoading" :data="uRows" @selection-change="(v: any) => (uSelection = v)" row-key="id" style="width: 100%">
            <el-table-column type="selection" width="42" />
            <el-table-column label="openid" min-width="180">
              <template #default="{ row }">
                <div class="cell-mono"><span class="mono ellipsis" :title="row.openid">{{ row.openid }}</span>
                  <el-button text size="small" @click="copy(row.openid)"><el-icon><CopyDocument /></el-icon></el-button></div>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="108">
              <template #default="{ row }">
                <el-tag size="small" effect="plain" :type="row.openid_type === 'user_openid' ? 'warning' : 'info'">{{ openidTypeLabel(row.openid_type) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="QQ 号（真实 / 虚拟）" min-width="150">
              <template #default="{ row }">
                <div class="id-cell">
                  <span class="mono">{{ row.qq_id || row.virtual_id }}</span>
                  <el-tag :type="statusTagType(row.status)" size="small" effect="light">{{ statusLabel(row.status) }}</el-tag>
                </div>
                <div class="small muted" v-if="row.qq_id && row.virtual_id">虚拟别名：{{ row.virtual_id }}</div>
              </template>
            </el-table-column>
            <el-table-column label="昵称 / 群名片" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">
                <div>{{ row.nickname || '—' }}</div>
                <div class="small muted" v-if="row.card">名片：{{ row.card }}</div>
              </template>
            </el-table-column>
            <el-table-column label="角色" width="78">
              <template #default="{ row }">
                <el-tag size="small" effect="plain" :type="row.role === 'owner' ? 'danger' : row.role === 'admin' ? 'warning' : 'info'">{{ roleLabel(row.role) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源" width="74">
              <template #default="{ row }"><el-tag size="small" effect="plain" type="info">{{ sourceLabel(row.source) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="置信度" width="84">
              <template #default="{ row }"><span v-if="row.confidence > 0" class="small">{{ Math.round(row.confidence * 100) }}%</span><span v-else class="muted small">—</span></template>
            </el-table-column>
            <el-table-column label="最近活跃" width="128">
              <template #default="{ row }"><span class="small muted">{{ fmtTime(row.last_seen_at, false) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="160" fixed="right">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="openUserBind(row)">{{ row.qq_id ? '改绑' : '绑定' }}</el-button>
                <el-button v-if="row.status === 'candidate'" size="small" link type="success" @click="confirmCand('user', row)">确认</el-button>
                <el-button v-if="row.status === 'candidate'" size="small" link type="warning" @click="rejectCand('user', row)">拒绝</el-button>
                <el-button v-if="row.status === 'confirmed'" size="small" link type="danger" @click="unbindUser(row)">解绑</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div class="empty-tip">暂无用户映射。收到官方消息后会自动建立虚拟 ID；可在测试工具注入事件，或绑定码绑定真实 QQ。</div>
            </template>
          </el-table>
          <div class="pager">
            <el-pagination background layout="total, sizes, prev, pager, next" :total="uTotal" v-model:current-page="uPage" v-model:page-size="uPageSize"
              :page-sizes="[10, 20, 50, 100]" @current-change="loadUsers" @size-change="() => { uPage = 1; loadUsers() }" />
          </div>
        </el-tab-pane>

        <!-- ============ 候选待确认 ============ -->
        <el-tab-pane name="candidate">
          <template #label>候选待确认 <el-badge :value="candTotal" :hidden="!candTotal" type="warning" class="tab-badge" /></template>
          <div class="toolbar" style="margin-bottom: 12px">
            <span class="muted">自动配对结果先进入候选列表，不会覆盖已确认映射。{{ config?.matching?.auto_confirm_group ? '群候选达到阈值会自动确认。' : '群候选需手动确认。' }}{{ config?.matching?.auto_confirm_user ? '用户候选达到阈值会自动确认。' : '用户候选默认不自动确认。' }}</span>
            <div style="flex: 1"></div>
            <el-button @click="loadCandidates"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
          </div>

          <div class="sub-title"><el-icon><ChatDotRound /></el-icon>群候选 <span class="muted small">（{{ candidates.groups.length }} 个）</span></div>
          <el-table v-loading="cLoading" :data="candidates.groups" style="width: 100%">
            <el-table-column label="官方群" min-width="210">
              <template #default="{ row }">
                <div>{{ row.group_name || row.meta?.official?.group_name || '（未知群名）' }}</div>
                <div class="mono small muted ellipsis" :title="row.group_openid">{{ row.group_openid }}</div>
              </template>
            </el-table-column>
            <el-table-column label="官方资料" min-width="150">
              <template #default="{ row }">
                <div class="small">人数：{{ row.meta?.official?.member_count || row.member_count || '未知' }}</div>
                <div class="small">机器人管理员：{{ row.meta?.official?.bot_is_admin === true ? '是' : row.meta?.official?.bot_is_admin === false ? '否' : '未知' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="候选野机群" min-width="180">
              <template #default="{ row }">
                <div>群号：<b class="mono">{{ row.meta?.candidate?.group_id || row.group_id }}</b></div>
                <div class="small muted">{{ row.meta?.candidate?.detail?.wild_name || '—' }}（{{ row.meta?.candidate?.detail?.wild_count ?? '?' }} 人）</div>
              </template>
            </el-table-column>
            <el-table-column label="匹配分" width="110">
              <template #default="{ row }">
                <div class="score" :class="scoreClass(row.confidence)">{{ Math.round((row.confidence || 0) * 100) }}%</div>
              </template>
            </el-table-column>
            <el-table-column label="打分明细" min-width="200">
              <template #default="{ row }">
                <div class="detail-chips">
                  <el-tag size="small" effect="plain">名称 {{ pct(row.meta?.candidate?.detail?.name) }}</el-tag>
                  <el-tag size="small" effect="plain" v-if="row.meta?.candidate?.detail?.count !== null && row.meta?.candidate?.detail?.count !== undefined">人数 {{ pct(row.meta?.candidate?.detail?.count) }}</el-tag>
                  <el-tag size="small" effect="plain" v-if="row.meta?.candidate?.detail?.admin !== null && row.meta?.candidate?.detail?.admin !== undefined">权限 {{ row.meta?.candidate?.detail?.admin ? '一致' : '不一致' }}</el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="success" plain @click="confirmCand('group', row)">确认</el-button>
                <el-button size="small" type="warning" plain @click="rejectCand('group', row)">拒绝</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="empty-tip">暂无群候选。点击右上角「从野机拉取群列表并扫描」生成候选。</div></template>
          </el-table>

          <div class="sub-title" style="margin-top: 20px"><el-icon><User /></el-icon>用户候选 <span class="muted small">（{{ candidates.users.length }} 个）</span></div>
          <el-table v-loading="cLoading" :data="candidates.users" style="width: 100%">
            <el-table-column label="官方用户" min-width="190">
              <template #default="{ row }">
                <div>{{ row.nickname || '（未知昵称）' }} <span class="small muted" v-if="row.card">/ {{ row.card }}</span></div>
                <div class="mono small muted ellipsis" :title="row.openid">{{ row.openid }}</div>
              </template>
            </el-table-column>
            <el-table-column label="候选 QQ" width="120">
              <template #default="{ row }"><b class="mono">{{ row.meta?.candidate?.qq_id || row.qq_id }}</b></template>
            </el-table-column>
            <el-table-column label="野机资料" min-width="150">
              <template #default="{ row }">
                <div>{{ row.meta?.candidate?.detail?.wild_nickname || '—' }} <span class="small muted" v-if="row.meta?.candidate?.detail?.wild_card">/ {{ row.meta?.candidate?.detail?.wild_card }}</span></div>
                <div class="small muted">角色：{{ roleLabel(row.role) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="匹配分" width="110">
              <template #default="{ row }"><div class="score" :class="scoreClass(row.confidence)">{{ Math.round((row.confidence || 0) * 100) }}%</div></template>
            </el-table-column>
            <el-table-column label="打分明细" min-width="190">
              <template #default="{ row }">
                <div class="detail-chips">
                  <el-tag size="small" effect="plain">名称 {{ pct(row.meta?.candidate?.detail?.name) }}</el-tag>
                  <el-tag size="small" effect="plain">角色 {{ pct(row.meta?.candidate?.detail?.role) }}</el-tag>
                  <el-tag size="small" effect="plain" v-if="row.meta?.candidate?.detail?.avatar !== null && row.meta?.candidate?.detail?.avatar !== undefined">头像 {{ pct(row.meta?.candidate?.detail?.avatar) }}</el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="success" plain @click="confirmCand('user', row)">确认</el-button>
                <el-button size="small" type="warning" plain @click="rejectCand('user', row)">拒绝</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="empty-tip">暂无用户候选。需要先在已确认的群里出现过官方用户，再拉取野机群成员进行比对。</div></template>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 群绑定对话框 -->
    <el-dialog v-model="groupDlg.visible" :title="groupDlg.isEdit ? '修改群绑定' : '手动绑定群'" width="520px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="官方群 openid（group_openid）" required>
          <el-input v-model="groupDlg.group_openid" :disabled="groupDlg.isEdit" placeholder="例如 8A1B2C3D4E5F..." />
          <div class="form-tip">在官方群 @机器人 发一条消息后，可在「消息与日志」或本页列表中看到该群 openid。</div>
        </el-form-item>
        <el-form-item label="真实群号" required>
          <el-input v-model="groupDlg.group_id" placeholder="例如 100200300" />
          <div class="form-tip">真实群号只能来自野机或人工确认，最多 10 位数字（例如 123456789）；未绑定群会自动分配 11 位虚拟 ID（20000000000 起）。</div>
        </el-form-item>
        <el-form-item label="群名（可选）">
          <el-input v-model="groupDlg.group_name" placeholder="用于在面板显示" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="groupDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="groupDlg.loading" @click="submitGroupBind">保存绑定</el-button>
      </template>
    </el-dialog>

    <!-- 用户绑定对话框 -->
    <el-dialog v-model="userDlg.visible" :title="userDlg.isEdit ? '修改用户绑定' : '手动绑定用户'" width="520px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="用户 openid" required>
          <el-input v-model="userDlg.openid" :disabled="userDlg.isEdit" placeholder="member_openid 或 user_openid" />
          <div class="form-tip">群内是 member_openid、单聊是 user_openid，两者不互通；同一个真实 QQ 可以对应多个 openid。</div>
        </el-form-item>
        <el-form-item label="真实 QQ 号" required>
          <el-input v-model="userDlg.qq_id" placeholder="例如 10002" />
        </el-form-item>
        <el-form-item label="昵称（可选）">
          <el-input v-model="userDlg.nickname" placeholder="用于在面板显示与查询" />
        </el-form-item>
        <el-form-item label="群名片（可选）">
          <el-input v-model="userDlg.card" placeholder="用于 sender.card" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="userDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="userDlg.loading" @click="submitUserBind">保存绑定</el-button>
      </template>
    </el-dialog>

    <!-- CSV 导入结果 -->
    <el-dialog v-model="importDlg.visible" title="CSV 导入结果" width="560px">
      <div class="import-summary">
        <el-statistic title="总行数" :value="importDlg.total" />
        <el-statistic title="成功" :value="importDlg.success" />
        <el-statistic title="失败" :value="importDlg.errors.length" />
      </div>
      <div v-if="importDlg.errors.length" style="margin-top: 14px">
        <div class="muted small" style="margin-bottom: 6px">错误明细：</div>
        <pre class="code-block" style="max-height: 220px">{{ importDlg.errors.join('\n') }}</pre>
      </div>
      <div class="form-tip" style="margin-top: 10px">CSV 格式：<span class="mono">openid,real_id,type,status,source,name,confidence,virtual_id,updated_at</span>（至少需要 openid 与 real_id 两列）。</div>
      <template #footer><el-button type="primary" @click="importDlg.visible = false">知道了</el-button></template>
    </el-dialog>

    <input ref="fileInput" type="file" accept=".csv,text/csv" style="display: none" @change="onFilePicked" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { api, buildQuery } from '../api'
import { useConfigStore } from '../stores/config'
import { useStatusStore } from '../stores/status'
import { copyText, debounce, fmtTime, roleLabel, statusLabel, statusTagType } from '../utils'

const configStore = useConfigStore()
const statusStore = useStatusStore()
const config = computed(() => configStore.config)
const bindCommand = computed(() => configStore.config?.security?.bind_command || '/绑定')

const activeTab = ref<'group' | 'user' | 'candidate'>('group')
const tabCounts = reactive({ group: 0, user: 0 })
const fileInput = ref<HTMLInputElement | null>(null)
let importKind: 'group' | 'user' = 'group'

// ---------------- 群映射 ----------------
const gRows = ref<any[]>([])
const gTotal = ref(0)
const gPage = ref(1)
const gPageSize = ref(20)
const gq = ref('')
const gStatus = ref('')
const gSort = ref('updated_at')
const gOrder = ref('desc')
const gLoading = ref(false)
const gSelection = ref<any[]>([])

async function loadGroups() {
  gLoading.value = true
  try {
    const r = await api('/groups', { query: { page: gPage.value, page_size: gPageSize.value, q: gq.value, status: gStatus.value, sort: gSort.value, order: gOrder.value } })
    gRows.value = r.items || []
    gTotal.value = r.total || 0
  } catch (e: any) {
    ElMessage.error(e?.message || '加载群映射失败')
  } finally {
    gLoading.value = false
  }
}
const debouncedLoadGroups = debounce(() => { gPage.value = 1; loadGroups() }, 350)
watch([gq, gStatus, gSort], debouncedLoadGroups)
function toggleOrder() { gOrder.value = gOrder.value === 'desc' ? 'asc' : 'desc'; loadGroups() }

// ---------------- 用户映射 ----------------
const uRows = ref<any[]>([])
const uTotal = ref(0)
const uPage = ref(1)
const uPageSize = ref(20)
const uq = ref('')
const uStatus = ref('')
const uSort = ref('last_seen_at')
const uOrder = ref('desc')
const uLoading = ref(false)
const uSelection = ref<any[]>([])

async function loadUsers() {
  uLoading.value = true
  try {
    const r = await api('/users', { query: { page: uPage.value, page_size: uPageSize.value, q: uq.value, status: uStatus.value, sort: uSort.value, order: uOrder.value } })
    uRows.value = r.items || []
    uTotal.value = r.total || 0
    if (tabCounts.user === 0 && r.total) tabCounts.user = r.total
  } catch (e: any) {
    ElMessage.error(e?.message || '加载用户映射失败')
  } finally {
    uLoading.value = false
  }
}
const debouncedLoadUsers = debounce(() => { uPage.value = 1; loadUsers() }, 350)
watch([uq, uStatus, uSort], debouncedLoadUsers)
function toggleUserOrder() { uOrder.value = uOrder.value === 'desc' ? 'asc' : 'desc'; loadUsers() }

// ---------------- 候选 ----------------
const candidates = reactive<{ groups: any[]; users: any[] }>({ groups: [], users: [] })
const cLoading = ref(false)
const candTotal = computed(() => candidates.groups.length + candidates.users.length)

async function loadCandidates() {
  cLoading.value = true
  try {
    const [g, u] = await Promise.all([api('/candidates', { query: { kind: 'group' } }), api('/candidates', { query: { kind: 'user' } })])
    candidates.groups = g.items || []
    candidates.users = u.items || []
  } catch (e: any) {
    ElMessage.error(e?.message || '加载候选失败')
  } finally {
    cLoading.value = false
  }
}

function onTabChange(name: any) {
  if (name === 'group') loadGroups()
  else if (name === 'user') loadUsers()
  else loadCandidates()
}

// ---------------- 扫描 / 批量 / 候选操作 ----------------
const scanning = ref(false)
const autoMatching = ref(false)

async function autoMatchAll() {
  try {
    await ElMessageBox.confirm(
      '一键自动配对所有人：会先拉取野机目录（群列表、群成员、好友），然后按当前「自动配对阈值」自动配对群和用户，并直接确认（包括已有候选）。\n\n' +
      '· 只匹配尚未绑定的虚拟群 / 虚拟用户，不会覆盖已确认的映射；\n' +
      '· 只使用群名、人数、管理员身份、昵称、群名片、角色、头像 dHash 打分，不使用好友备注名；\n' +
      '· 低于阈值 70% 的不会被配对。建议完成后到「候选待确认」或用户列表检查。',
      '一键自动配对所有人', { type: 'warning', confirmButtonText: '开始自动配对', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  autoMatching.value = true
  try {
    const r = await api('/mappings/auto_match', { method: 'POST', body: { pull: true } })
    const extra = r.pull_error ? `（拉取提示：${r.pull_error}）` : ''
    ElMessage.success({ message: `自动配对完成：群 ${r.groups_proposed + r.groups_confirmed} 个、用户 ${r.users_proposed + r.users_confirmed} 个${r.failed ? '，冲突/失败 ' + r.failed + ' 个' : ''}${extra}`, duration: 5000 })
    await refreshCurrent()
    await loadUsers()
  } catch (e: any) {
    ElMessage.error(e?.message || '自动配对失败')
  } finally {
    autoMatching.value = false
  }
}

async function doScan() {
  scanning.value = true
  try {
    const r = await api('/mappings/scan', { method: 'POST', body: { pull: true } })
    const extra = r.pull_error ? `（${r.pull_error}）` : ''
    ElMessage.success(`扫描完成：新增群候选 ${r.groups_proposed} 个、用户候选 ${r.users_proposed} 个${extra}`)
    await Promise.all([loadGroups(), loadCandidates()])
  } catch (e: any) {
    ElMessage.error(e?.message || '扫描失败')
  } finally {
    scanning.value = false
  }
}

async function confirmCand(kind: string, row: any) {
  try {
    await api('/candidates/confirm', { method: 'POST', body: { kind, id: row.id } })
    ElMessage.success('已确认该映射')
    await refreshCurrent()
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

async function rejectCand(kind: string, row: any) {
  try {
    await ElMessageBox.confirm('拒绝后将把该条恢复为未绑定（虚拟）状态，并把提议的真实号码加入拒绝列表，不再自动提议。确定拒绝吗？', '拒绝对候选', { type: 'warning', confirmButtonText: '拒绝', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/candidates/reject', { method: 'POST', body: { kind, id: row.id } })
    ElMessage.success('已拒绝')
    await refreshCurrent()
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

async function refreshCurrent() {
  await Promise.all([loadGroups(), loadCandidates()])
  if (activeTab.value === 'user') await loadUsers()
}

async function batch(kind: 'group' | 'user', action: string) {
  const selection = kind === 'group' ? gSelection.value : uSelection.value
  if (!selection.length) return
  const actionText: Record<string, string> = { unbind: '解绑', confirm: '确认候选', reject: '拒绝候选' }
  try {
    await ElMessageBox.confirm(`确定要对选中的 ${selection.length} 项执行「${actionText[action] || action}」吗？${action === 'unbind' ? '解绑后这些映射会回到虚拟 ID 状态，真实号码信息保留为候选记录。' : ''}`, '批量操作确认', { type: 'warning', confirmButtonText: '执行', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    const r = await api('/mappings/batch', { method: 'POST', body: { kind, action, ids: selection.map((x) => x.id) } })
    ElMessage.success(`批量操作完成：成功 ${r.done} 项${r.failed ? `，失败 ${r.failed} 项` : ''}`)
    await refreshCurrent()
    if (kind === 'user') await loadUsers()
  } catch (e: any) {
    ElMessage.error(e?.message || '批量操作失败')
  }
}

// ---------------- 群绑定对话框 ----------------
const groupDlg = reactive({ visible: false, isEdit: false, loading: false, group_openid: '', group_id: '', group_name: '' })
function openGroupBind(row?: any) {
  groupDlg.isEdit = !!row
  groupDlg.group_openid = row?.group_openid || ''
  groupDlg.group_id = row?.group_id ? String(row.group_id) : ''
  groupDlg.group_name = row?.group_name || row?.meta?.official?.group_name || row?.meta?.wild?.group_name || ''
  groupDlg.visible = true
}
async function submitGroupBind() {
  const gid = parseInt(groupDlg.group_id, 10)
  if (!groupDlg.group_openid.trim()) { ElMessage.warning('请填写官方群 openid'); return }
  if (!Number.isFinite(gid) || gid <= 0) { ElMessage.warning('真实群号必须为正整数'); return }
  if (gid > 9999999999) { ElMessage.warning('群号超出有效范围（最多 10 位数字）'); return }
  groupDlg.loading = true
  try {
    await api('/groups/bind', { method: 'POST', body: { group_openid: groupDlg.group_openid.trim(), group_id: gid, group_name: groupDlg.group_name.trim() || undefined } })
    ElMessage.success('群绑定已保存')
    groupDlg.visible = false
    await loadGroups()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    groupDlg.loading = false
  }
}
async function unbindGroup(row: any) {
  try {
    await ElMessageBox.confirm(`确定要解绑群 ${row.group_name || row.group_openid} 与真实群号 ${row.group_id} 的绑定吗？解绑后下游将看到虚拟 ID ${row.virtual_id}（虚拟 ID 会保留为别名）。`, '解绑群映射', { type: 'warning', confirmButtonText: '解绑', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/groups/unbind', { method: 'POST', body: { group_openid: row.group_openid } })
    ElMessage.success('已解绑')
    await loadGroups()
  } catch (e: any) {
    ElMessage.error(e?.message || '解绑失败')
  }
}

// ---------------- 用户绑定对话框 ----------------
const userDlg = reactive({ visible: false, isEdit: false, loading: false, openid: '', qq_id: '', nickname: '', card: '' })
function openUserBind(row?: any) {
  userDlg.isEdit = !!row
  userDlg.openid = row?.openid || ''
  userDlg.qq_id = row?.qq_id ? String(row.qq_id) : ''
  userDlg.nickname = row?.nickname || ''
  userDlg.card = row?.card || ''
  userDlg.visible = true
}
async function submitUserBind() {
  const qq = parseInt(userDlg.qq_id, 10)
  if (!userDlg.openid.trim()) { ElMessage.warning('请填写 openid'); return }
  if (!Number.isFinite(qq) || qq <= 0) { ElMessage.warning('真实 QQ 号必须为正整数'); return }
  if (qq > 9999999999) { ElMessage.warning('QQ 号超出有效范围（最多 10 位数字）'); return }
  userDlg.loading = true
  try {
    await api('/users/bind', { method: 'POST', body: { openid: userDlg.openid.trim(), qq_id: qq, nickname: userDlg.nickname.trim() || undefined, card: userDlg.card.trim() || undefined } })
    ElMessage.success('用户绑定已保存')
    userDlg.visible = false
    await loadUsers()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    userDlg.loading = false
  }
}
async function unbindUser(row: any) {
  try {
    await ElMessageBox.confirm(`确定要解绑 ${row.nickname || row.openid} 与 QQ ${row.qq_id} 的绑定吗？解绑后下游将看到虚拟 ID ${row.virtual_id}。`, '解绑用户映射', { type: 'warning', confirmButtonText: '解绑', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api('/users/unbind', { method: 'POST', body: { openid: row.openid } })
    ElMessage.success('已解绑')
    await loadUsers()
  } catch (e: any) {
    ElMessage.error(e?.message || '解绑失败')
  }
}

// ---------------- CSV 导入导出 ----------------
function exportCsv(kind: 'group' | 'user') {
  const status = kind === 'group' ? gStatus.value : uStatus.value
  const a = document.createElement('a')
  a.href = '/api/mappings/export' + buildQuery({ kind, status })
  a.download = ''
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  ElMessage.success('已开始导出 CSV')
}

function pickImport(kind: 'group' | 'user') {
  importKind = kind
  if (fileInput.value) {
    fileInput.value.value = ''
    fileInput.value.click()
  }
}

const importDlg = reactive({ visible: false, total: 0, success: 0, errors: [] as string[] })
async function onFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files && input.files[0]
  if (!file) return
  try {
    const text = await file.text()
    const r = await api('/mappings/import', { method: 'POST', body: { kind: importKind, csv: text } })
    importDlg.total = r.total
    importDlg.success = r.success
    importDlg.errors = r.errors || []
    importDlg.visible = true
    await Promise.all([loadGroups(), loadUsers()])
  } catch (e: any) {
    ElMessage.error(e?.message || '导入失败')
  }
}

// ---------------- 辅助 ----------------
function sourceLabel(s?: string) {
  return s === 'manual' ? '人工' : s === 'token' ? '身份码' : s === 'auto' ? '自动' : s || '—'
}
function openidTypeLabel(t?: string) {
  return t === 'user_openid' ? '单聊' : t === 'member_openid' ? '群成员' : '未知'
}
function pct(v: any) {
  if (v === null || v === undefined) return '—'
  return Math.round(Number(v) * 100) + '%'
}
function scoreClass(v: number) {
  const n = Number(v || 0)
  return n >= 0.85 ? 'score-high' : n >= 0.7 ? 'score-mid' : 'score-low'
}
async function copy(text: string) {
  const ok = await copyText(text)
  ok ? ElMessage.success('已复制') : ElMessage.warning('复制失败')
}

const refreshOnTick = debounce(async () => {
  try {
    await loadCandidates()
    if (activeTab.value === 'group') await loadGroups()
    else if (activeTab.value === 'user') await loadUsers()
    const [g, u] = await Promise.all([api('/groups', { query: { page: 1, page_size: 1 } }), api('/users', { query: { page: 1, page_size: 1 } })])
    tabCounts.group = g.total || 0
    tabCounts.user = u.total || 0
  } catch {
    // ignore
  }
}, 400)
watch(() => statusStore.mappingsTick, refreshOnTick)

onMounted(async () => {
  await configStore.ensure()
  await Promise.all([loadGroups(), loadCandidates()])
  api('/groups', { query: { page: 1, page_size: 1 } }).then((g) => { tabCounts.group = g.total || 0 }).catch(() => {})
  api('/users', { query: { page: 1, page_size: 1 } }).then((u) => { tabCounts.user = u.total || 0 }).catch(() => {})
})
</script>

<style scoped>
.tab-badge {
  margin-left: 4px;
}
.tab-badge :deep(.el-badge__content) {
  transform: translate(20%, -40%);
}
.cell-mono {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
}
.cell-mono .mono {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.id-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.batch-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  margin-bottom: 10px;
  border: 1px dashed var(--el-color-primary);
  border-radius: 8px;
  background: var(--accent-soft);
  font-size: 13px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}
.sub-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 14px;
  margin-bottom: 8px;
}
.score {
  font-weight: 700;
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}
.score-high {
  color: var(--ok);
}
.score-mid {
  color: var(--warn);
}
.score-low {
  color: var(--bad);
}
.detail-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.import-summary {
  display: flex;
  gap: 40px;
}
</style>
