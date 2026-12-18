import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { title: '登录', public: true } },
  {
    path: '/',
    component: () => import('../layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '总览' } },
      { path: 'chat', name: 'chat', component: () => import('../views/ChatView.vue'), meta: { title: '在线对话' } },
      { path: 'official', name: 'official', component: () => import('../views/OfficialView.vue'), meta: { title: '官方机器人' } },
      { path: 'uplink', name: 'uplink', component: () => import('../views/UplinkView.vue'), meta: { title: 'OneBot 上联' } },
      { path: 'downlink', name: 'downlink', component: () => import('../views/DownlinkView.vue'), meta: { title: 'OneBot 下联' } },
      { path: 'mappings', name: 'mappings', component: () => import('../views/MappingsView.vue'), meta: { title: '映射管理' } },
      { path: 'bindcodes', name: 'bindcodes', component: () => import('../views/BindCodesView.vue'), meta: { title: '绑定码管理' } },
      { path: 'logs', name: 'logs', component: () => import('../views/LogsView.vue'), meta: { title: '消息与日志' } },
      { path: 'offline-notice', name: 'offline-notice', component: () => import('../views/OfflineNoticeView.vue'), meta: { title: '掉线提示' } },
      { path: 'diagnostics', name: 'diagnostics', component: () => import('../views/DiagnosticsView.vue'), meta: { title: '配置 / 诊断' } },
      { path: 'test', name: 'test', component: () => import('../views/TestToolsView.vue'), meta: { title: '测试工具' } },
      { path: 'system', name: 'system', component: () => import('../views/SystemView.vue'), meta: { title: '系统' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.refresh()
  if (to.meta.public) {
    if (to.path === '/login' && auth.authenticated) return '/dashboard'
    return true
  }
  if (!auth.authenticated) {
    return { path: '/login', query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined }
  }
  return true
})

router.afterEach((to) => {
  const title = to.meta.title ? `${to.meta.title} · NIGHTMCQQBotBridge` : 'NIGHTMCQQBotBridge 管理面板'
  document.title = title
})

export default router
