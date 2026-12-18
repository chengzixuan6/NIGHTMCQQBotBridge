<template>
  <router-view />
</template>

<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from './stores/auth'
import { useStatusStore } from './stores/status'

const auth = useAuthStore()
const status = useStatusStore()
const router = useRouter()

function onUnauthorized() {
  auth.authenticated = false
  status.disconnect()
  if (router.currentRoute.value.path !== '/login') {
    router.push('/login')
  }
}

onMounted(() => {
  window.addEventListener('qqb-unauthorized', onUnauthorized)
  status.fetchStatus().catch(() => {})
})

onUnmounted(() => {
  window.removeEventListener('qqb-unauthorized', onUnauthorized)
})
</script>
