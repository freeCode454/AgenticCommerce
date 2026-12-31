<script setup lang="ts">
import { computed } from 'vue'
import { useResource } from '@/composables/useResource'
import { modelTypes, vendors } from '@/config/models'
import type { EffectiveModel } from '@/types'

const props = defineProps<{ kinds?: string[] }>()
const { data, error, reload } = useResource<{ effective: EffectiveModel[] }>('/providers/effective')
const models = computed(() => data.value?.effective?.filter(item => !props.kinds || props.kinds.includes(item.type)) || [])
</script>
<template>
  <details v-if="models.length" class="model-details">
    <summary>本次模型 · {{ models.some(m => m.runtime_status !== 'ready') ? '部分未配置' :
      models.every(m => m.source === 'workspace') ? '企业默认' :
      models.every(m => m.source === 'personal') ? '我的模型' : '个人与企业混用' }}</summary>
    <p v-for="item in models" :key="item.type">
      <strong>{{ modelTypes[item.type] }}</strong>
      {{ item.runtime_status === 'ready' ? (item.source === 'personal' ? '个人' : '企业') + ' · ' +
        vendors[item.service || '']?.name + ' / ' + item.model : '请先配置模型和密钥' }}
    </p>
    <RouterLink to="/providers">管理模型</RouterLink>
  </details>
  <p v-else-if="error" class="field-help">暂时无法查看本次模型。<button type="button" class="text-btn" @click="reload()">重试</button></p>
</template>
<style scoped>
.model-details { margin: 12px 0; font-size: 13px; color: var(--text-muted); overflow-wrap: anywhere; }
summary { cursor: pointer; padding: 9px 0; color: var(--text-main); font-weight: 550; }
p { margin-bottom: 6px; }
strong { display: inline-block; min-width: 92px; }
a, button { color: var(--primary-hover); }
</style>
