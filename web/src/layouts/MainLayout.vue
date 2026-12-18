<template>
  <div class="layout">
    <aside class="aside" :class="{ collapsed }">
      <div class="brand" @click="router.push('/dashboard')">
        <div class="logo">Q</div>
        <div v-show="!collapsed" class="brand-text">
          <div class="name">NIGHTMCQQBotBridge</div>
          <div class="sub">QQ 机器人桥接服务</div>
        </div>
      </div>
      <el-scrollbar class="menu-scroll">
        <el-menu :default-active="activeMenu" router :collapse="collapsed" :collapse-transition="false" class="side-menu">
          <el-menu-item v-for="m in menus" :key="m.path" :index="m.path">
            <el-icon><component :is="m.icon" /></el-icon>
            <template #title>{{ m.title }}</template>
          </el-menu-item>
        </el-menu>
      </el-scrollbar>
      <div v-show="!collapsed" class="aside-footer">NIGHTMCQQBotBridge v{{ auth.version || '1.0.0' }}</div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar-left">
          <el-button text class="collapse-btn" @click="collapsed = !collapsed" :title="collapsed ? '展开导航' : '收起导航'">
            <el-icon :size="18"><Expand v-if="collapsed" /><Fold v-else /></el-icon>
          </el-button>
          <div class="page-title">{{ route.meta.title || '总览' }}</div>
        </div>
        <div class="topbar-right">
          <div class="pill" :title="officialTip">
            <span class="dot" :class="officialOnline ? 'ok' : 'bad'"></span>
            <span>官方机器人</span><strong>{{ officialOnline ? '在线' : '离线' }}</strong>
          </div>
          <div class="pill" :title="onebotTip">
            <span class="dot" :class="onebotOnline ? 'ok' : 'bad'"></span>
            <span>野机</span><strong>{{ onebotOnline ? '在线' : '离线' }}</strong>
          </div>
          <div class="pill hide-sm" title="已连接的下游 OneBot 客户端数量">
            <el-icon><Share /></el-icon>
            <span>下游</span><strong>{{ downlinkCount }}</strong>
          </div>
          <div class="pill hide-sm" title="CPU 使用率">
            <el-icon><Cpu /></el-icon>
            <strong>{{ sys.cpu_percent ?? 0 }}%</strong>
          </div>
          <div class="pill hide-md" title="内存使用率">
            <el-icon><Coin /></el-icon>
            <strong>{{ sys.memory_percent ?? 0 }}%</strong>
          </div>
          <div class="pill hide-md" title="服务运行时长">
            <el-icon><Timer /></el-icon>
            <strong>{{ uptimeText }}</strong>
          </div>
          <el-tooltip :content="isDark ? '切换浅色主题' : '切换深色主题'" placement="bottom">
            <el-button circle text class="icon-btn" @click="toggleTheme">
              <el-icon :size="17"><Sunny v-if="isDark" /><Moon v-else /></el-icon>
            </el-button>
          </el-tooltip>
          <el-dropdown trigger="click" @command="onUserCommand">
            <span class="user-btn">
              <el-icon :size="17"><User /></el-icon>
              <span class="hide-sm">管理员</span>
              <el-icon :size="12"><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="system"><el-icon><Setting /></el-icon>系统设置</el-dropdown-item>
                <el-dropdown-item command="logout" divided><el-icon><SwitchButton /></el-icon>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main class="content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import { useStatusStore } from '../stores/status'
import { fmtDuration } from '../utils'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const statusStore = useStatusStore()

const collapsed = ref(window.innerWidth < 1200)
const isDark = ref(document.documentElement.classList.contains('dark'))

const menus = [
  { path: '/dashboard', title: '总览', icon: 'Odometer' },
  { path: '/chat', title: '在线对话', icon: 'ChatLineRound' },
  { path: '/official', title: '官方机器人', icon: 'ChatDotRound' },
  { path: '/uplink', title: 'OneBot 上联', icon: 'Connection' },
  { path: '/downlink', title: 'OneBot 下联', icon: 'Share' },
  { path: '/mappings', title: '映射管理', icon: 'Collection' },
  { path: '/bindcodes', title: '绑定码管理', icon: 'Key' },
  { path: '/logs', title: '消息与日志', icon: 'Document' },
  { path: '/offline-notice', title: '掉线提示', icon: 'Bell' },
  { path: '/diagnostics', title: '配置 / 诊断', icon: 'FirstAidKit' },
  { path: '/test', title: '测试工具', icon: 'MagicStick' },
  { path: '/system', title: '系统', icon: 'Setting' },
]

const activeMenu = computed(() => route.path)
const st = computed(() => statusStore.status || {})
const officialOnline = computed(() => !!st.value.health?.official_online)
const onebotOnline = computed(() => !!st.value.health?.onebot_online)
const downlinkCount = computed(() => st.value.downlink?.client_count ?? 0)
const sys = computed(() => st.value.system || {})
const uptimeText = computed(() => fmtDuration(st.value.uptime || 0))
const officialTip = computed(() => {
  const o = st.value.official || {}
  if (officialOnline.value) return `官方机器人在线${o.bot?.username ? '：' + o.bot.username : ''}`
  return `官方机器人离线${o.reason ? '：' + o.reason : ''}`
})
const onebotTip = computed(() => {
  const o = st.value.onebot || {}
  if (onebotOnline.value) return `野机 OneBot 在线${o.self_id ? '，self_id=' + o.self_id : ''}`
  return `野机 OneBot 离线${o.reason ? '：' + o.reason : ''}`
})

function toggleTheme() {
  isDark.value = !isDark.value
  document.documentElement.classList.toggle('dark', isDark.value)
  try {
    localStorage.setItem('qqb-theme', isDark.value ? 'dark' : 'light')
  } catch {
    // ignore
  }
}

async function onUserCommand(cmd: string) {
  if (cmd === 'system') {
    router.push('/system')
  } else if (cmd === 'logout') {
    try {
      await ElMessageBox.confirm('确定要退出登录吗？', '退出登录', { type: 'warning', confirmButtonText: '退出', cancelButtonText: '取消' })
    } catch {
      return
    }
    await auth.logout()
    statusStore.disconnect()
    ElMessage.success('已退出登录')
    router.push('/login')
  }
}

onMounted(() => {
  if (auth.authenticated) statusStore.connect()
  statusStore.fetchStatus().catch(() => {})
})

onUnmounted(() => {
  // 保持连接由 App 生命周期管理
})
</script>

<style scoped>
.layout {
  display: flex;
  height: 100%;
  width: 100%;
  overflow: hidden;
  background: var(--bg);
}

.aside {
  width: var(--aside-w);
  flex: none;
  display: flex;
  flex-direction: column;
  background: var(--panel);
  border-right: 1px solid var(--border);
  transition: width 0.18s ease;
  z-index: 5;
  overflow: hidden;
}
.aside.collapsed {
  width: var(--aside-w-collapsed);
}
.brand {
  height: var(--header-h);
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 14px;
  cursor: pointer;
  border-bottom: 1px solid var(--border);
  overflow: hidden;
}
.brand .logo {
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: 10px;
  background: linear-gradient(135deg, #3b82f6, #6366f1);
  color: #fff;
  font-weight: 800;
  font-size: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6px 14px rgba(59, 130, 246, 0.3);
}
.brand-text {
  min-width: 0;
  line-height: 1.2;
  white-space: nowrap;
}
.brand-text .name {
  font-weight: 700;
  font-size: 12.5px;
  letter-spacing: 0;
}
.brand-text .sub {
  font-size: 11px;
  color: var(--muted);
  margin-top: 2px;
}
.menu-scroll {
  flex: 1;
  min-height: 0;
}
.side-menu {
  border-right: none;
  background: transparent;
  padding: 8px 8px;
  --el-menu-item-height: 42px;
  --el-menu-bg-color: transparent;
  --el-menu-hover-bg-color: var(--accent-soft);
  --el-menu-text-color: var(--muted);
  --el-menu-active-color: var(--el-color-primary);
  --el-menu-item-font-size: 13.5px;
}
.side-menu:not(.el-menu--collapse) {
  width: 100%;
}
.side-menu .el-menu-item {
  border-radius: 8px;
  margin-bottom: 2px;
}
.side-menu .el-menu-item.is-active {
  background: var(--accent-soft);
  font-weight: 600;
}
.aside-footer {
  flex: none;
  padding: 10px 16px;
  font-size: 11px;
  color: var(--muted);
  border-top: 1px solid var(--border);
  white-space: nowrap;
}

.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.topbar {
  height: var(--header-h);
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 18px 0 10px;
  background: color-mix(in srgb, var(--panel) 88%, transparent);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
  z-index: 4;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.collapse-btn {
  padding: 6px;
  height: 32px;
  width: 32px;
  color: var(--muted);
}
.page-title {
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  overflow: hidden;
}
.icon-btn {
  width: 32px;
  height: 32px;
  padding: 0;
  color: var(--muted);
}
.user-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 13px;
  color: var(--text);
  cursor: pointer;
  border: 1px solid transparent;
  white-space: nowrap;
  outline: none;
}
.user-btn:hover {
  background: var(--accent-soft);
}
.content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 18px 20px 28px;
}
@media (max-width: 1366px) {
  .content {
    padding: 14px 14px 22px;
  }
  .topbar {
    padding: 0 12px 0 8px;
  }
  .topbar-right {
    gap: 6px;
  }
}
</style>
