<template>
  <span class="u-avatar" :style="wrapStyle" :title="alt || text">
    <img v-if="ok && src" :src="src" :alt="alt || text" @error="ok = false" />
    <span v-else class="u-avatar-text" :style="{ fontSize: Math.max(10, Math.round(sz * 0.42)) + 'px' }">{{ text }}</span>
  </span>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{ src?: string; text?: string; alt?: string; size?: number; round?: boolean; color?: string }>()
const ok = ref(true)
watch(() => props.src, () => { ok.value = true })

const PALETTE = [
  'linear-gradient(135deg,#3b82f6,#6366f1)', 'linear-gradient(135deg,#10b981,#059669)',
  'linear-gradient(135deg,#f59e0b,#d97706)', 'linear-gradient(135deg,#ef4444,#dc2626)',
  'linear-gradient(135deg,#8b5cf6,#7c3aed)', 'linear-gradient(135deg,#06b6d4,#0891b2)',
  'linear-gradient(135deg,#ec4899,#db2777)',
]
const sz = computed(() => props.size || 34)
const text = computed(() => String(props.text || '?').trim().slice(0, 1) || '?')
const color = computed(() => {
  if (props.color) return props.color
  const s = String(props.text || props.src || '0')
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0
  return PALETTE[h % PALETTE.length]
})
const wrapStyle = computed(() => ({
  width: sz.value + 'px',
  height: sz.value + 'px',
  borderRadius: props.round ? '50%' : Math.round(sz.value * 0.28) + 'px',
  background: ok.value && props.src ? 'var(--panel-2)' : color.value,
}))
</script>

<style scoped>
.u-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  overflow: hidden;
  color: #fff;
  font-weight: 700;
  line-height: 1;
  user-select: none;
}
.u-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.u-avatar-text {
  color: #fff;
}
</style>
