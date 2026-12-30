<script setup lang="ts">
import { computed, ref } from 'vue'
import client from '@/api/client'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
import type { Member, Sku } from '@/types'
import { accountName, errorMessage } from '@/utils/format'
import AppDialog from './AppDialog.vue'
import PageState from './PageState.vue'

const props = defineProps<{ product: Sku }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const { data, loading, error, errorCode, reload } = useResource<{ items: Member[] }>('/workspace/members')
const previous = props.product.assignee_ids || []
const selected = ref([...previous])
const search = ref(''), failure = ref(''), busy = ref(false)
const ui = useUiStore()
const members = computed(() => (data.value?.items || []).filter(m => m.status === 'active'
  && [accountName(m), m.email].some(s => s?.toLowerCase().includes(search.value.trim().toLowerCase()))))
async function save() {
  if (busy.value || !selected.value.length) return
  busy.value = true
  failure.value = ''
  try {
    await client.put('/skus/' + props.product.id + '/assignees', {
      previous_ids: previous, assignee_ids: selected.value,
    })
    ui.notify('商品负责人已更新')
    emit('saved')
  } catch (cause) {
    failure.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppDialog :model-value="true" title="设置商品负责人" :busy="busy"
    description="可选择一人或多人。每位负责人都能修改商品、生成内容、审核并批准交付。移除后仍可查看公司成果。"
    @update:model-value="emit('close')">
    <strong class="product-name">{{ product.name }}</strong>
    <PageState :loading="loading" :error="error" :error-code="errorCode" @retry="reload">
      <input v-if="(data?.items.length || 0) > 6" v-model="search" class="input" type="search" aria-label="搜索负责人" placeholder="搜索姓名或邮箱" />
      <label v-for="m in members" :key="m.id" class="candidate">
        <input v-model="selected" type="checkbox" :value="m.id" :disabled="busy" />
        <span>{{ accountName(m) }} <small v-if="m.role === 'admin'">企业管理员</small><span class="subtle">{{ m.email }}</span></span>
      </label>
      <p v-if="!members.length" class="subtle mt-4">没有匹配的在职成员。</p>
      <p v-if="data?.items.length === 1" class="subtle mt-4">可在右上角「工作空间设置」邀请同事加入。</p>
    </PageState>
    <p v-if="failure" class="form-error" role="alert">{{ failure }}</p>
    <template #footer>
      <span class="subtle">已选 {{ selected.length }} 人</span>
      <button class="btn btn-secondary" :disabled="busy" @click="emit('close')">取消</button>
      <button class="btn btn-primary" :disabled="loading || !!error || busy || !selected.length" @click="save">保存负责人</button>
    </template>
  </AppDialog>
</template>
<style scoped>
.product-name { display: block; padding-bottom: 14px; overflow-wrap: anywhere; }
.candidate { display: flex; gap: 14px; align-items: center; border-bottom: 1px solid var(--border); padding: 12px 6px; cursor: pointer; overflow-wrap: anywhere; }
.candidate .subtle { display: block; }
.candidate:hover, .candidate:focus-within { background: var(--surface-blue); }
.candidate input { flex: none; width: 17px; height: 17px; accent-color: var(--primary); }
.candidate small { font-size: 12px; color: var(--primary); }
</style>
