<template>
  <div class="login-wrap">
    <div class="login-card">
      <div class="login-brand">
        <div class="logo">Q</div>
        <div>
          <h1>NIGHTMCQQBotBridge</h1>
          <p>QQ 官方机器人 × OneBot v11 桥接服务</p>
        </div>
      </div>

      <el-alert
        v-if="!auth.initialized"
        type="info"
        :closable="false"
        show-icon
        title="首次启动"
        description="请设置管理员密码（至少 6 位）。之后每次打开面板都需要用它登录。"
        style="margin-bottom: 18px"
      />

      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent>
        <el-form-item :label="auth.initialized ? '管理员密码' : '设置管理员密码'" prop="password">
          <el-input v-model="form.password" type="password" show-password size="large" placeholder="请输入密码" @keyup.enter="submit" />
        </el-form-item>
        <el-form-item v-if="!auth.initialized" label="确认密码" prop="confirm">
          <el-input v-model="form.confirm" type="password" show-password size="large" placeholder="请再次输入密码" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" size="large" style="width: 100%; margin-top: 4px" :loading="loading" @click="submit">
          {{ auth.initialized ? '登 录' : '设置密码并进入' }}
        </el-button>
      </el-form>

      <div class="login-foot">v{{ auth.version || '1.0.0' }} · 服务默认仅监听 127.0.0.1</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ password: '', confirm: '' })

const rules: FormRules = {
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    {
      validator: (_rule: any, value: string, cb: any) => {
        if (!auth.initialized && value && value.length < 6) return cb(new Error('密码至少 6 位'))
        cb()
      },
      trigger: 'blur',
    },
  ],
  confirm: [
    {
      validator: (_rule: any, value: string, cb: any) => {
        if (!auth.initialized) {
          if (!value) return cb(new Error('请再次输入密码'))
          if (value !== form.password) return cb(new Error('两次输入的密码不一致'))
        }
        cb()
      },
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  loading.value = true
  try {
    if (!auth.initialized) {
      await auth.setupPassword(form.password)
      ElMessage.success('管理员密码已设置，欢迎使用 NIGHTMCQQBotBridge')
    } else {
      await auth.login(form.password)
      ElMessage.success('登录成功')
    }
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') ? route.query.redirect : '/dashboard'
    router.push(redirect)
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!auth.loaded) await auth.refresh()
})
</script>

<style scoped>
.login-foot {
  margin-top: 18px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}
</style>
