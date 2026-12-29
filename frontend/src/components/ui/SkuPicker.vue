<script setup lang="ts">
import { ref, watch, onUnmounted } from 'vue'
import { useCollection } from '@/composables/useCollection'
import type { Sku } from '@/types'
import AppIcon from './AppIcon.vue'
import PageState from './PageState.vue'
import MediaPreview from './MediaPreview.vue'
import PaginationBar from './PaginationBar.vue'
const props = withDefaults(defineProps<{ modelValue: Sku[]; multiple?: boolean; busy?: boolean }>(), {
  multiple: false,
})
const emit = defineEmits<{ 'update:modelValue': [value: Sku[]] }>()
const list = useCollection<Sku>('/skus', 8, { writable: 'true' }),
  query = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(() => {
    list.params.q = query.value.trim() || undefined
    void list.reload(true)
  }, 300)
})
onUnmounted(() => clearTimeout(timer))
function choose(sku: Sku) {
  if (props.busy) return
  const present = props.modelValue.some((item) => item.id === sku.id)
  if (props.multiple) {
    if (!present && props.modelValue.length >= 100) return
    emit(
      'update:modelValue',
      present ? props.modelValue.filter((item) => item.id !== sku.id) : [...props.modelValue, sku],
    )
  } else emit('update:modelValue', [sku])
}
</script>
<template>
  <div class="search-input">
    <AppIcon name="search" :size="18" />
    <input
      v-model="query"
      type="search"
      :disabled="busy"
      aria-label="搜索可选商品"
      @keydown.enter.prevent
      placeholder="搜索商品名称或编码"
    />
  </div>
  <div v-if="modelValue.length" class="chosen-products">
    <button
      v-for="item in modelValue"
      :key="item.id"
      type="button"
      :title="'移除 ' + item.name"
      :aria-label="'移除 ' + item.name"
      :disabled="busy"
      @click="multiple ? choose(item) : emit('update:modelValue', [])"
    >
      <span>{{ item.name }}</span><AppIcon name="close" :size="14" />
    </button>
  </div>
  <PageState
    :loading="list.loading"
    :error="list.error"
    :error-code="list.errorCode"
    :empty="!list.items.length"
    title="没有找到商品"
    description="换个关键词、录入新商品，或请企业管理员将你设为商品负责人。"
    icon="box"
    @retry="list.reload()"
  >
    <div class="choice-list">
      <label v-for="sku in list.items" :key="sku.id" class="choice-row">
        <input
          :type="multiple ? 'checkbox' : 'radio'"
          :name="multiple ? undefined : 'chosen-sku'"
          :checked="modelValue.some((item) => item.id === sku.id)"
          :disabled="
            busy || (multiple && modelValue.length >= 100 && !modelValue.some((item) => item.id === sku.id))
          "
          @change="choose(sku)"
        />
        <span class="product-thumb">
          <MediaPreview :src="sku.images?.[0]" alt="" compact />
        </span>
        <span>
          <strong :title="sku.name">{{ sku.name }}</strong>
          <small>{{ sku.code }} · {{ sku.category }}</small>
        </span>
      </label>
    </div>
    <PaginationBar
      v-if="list.total > list.size || list.page > 1"
      :page="list.page"
      :size="list.size"
      :total="list.total"
      :loading="list.loading || busy"
      @change="list.page = $event"
    />
  </PageState>
</template>
