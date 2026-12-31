<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCollection } from '@/composables/useCollection'
import type { Task } from '@/types'
import { dateText, platformText } from '@/utils/format'
import { revisionLabels, stageName } from '@/config/workflow'
import PageHeading from '@/components/ui/PageHeading.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageState from '@/components/ui/PageState.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import TaskCreateDialog from '@/components/ui/TaskCreateDialog.vue'
import { channels, findChannel } from '@/config/channels'
const statuses = [
  { id: '', name: '全部任务' },
  { id: 'pending', name: '待处理' },
  { id: 'running', name: '创作中' },
  { id: 'retrying', name: '重新创作中' },
  { id: 'completed', name: '已完成' },
  { id: 'failed', name: '执行失败' },
  { id: 'review_required', name: '待重新审核' },
  { id: 'canceled', name: '已取消' },
]
const route = useRoute(),
  router = useRouter()
const status = computed({
  get: () => statuses.find(s => s.id === route.query.status)?.id || '',
  set: (value: string) => { void router.replace({ query: { ...route.query, status: value || undefined, outcome: undefined } }) },
})
const mine = computed({
  get: () => route.query.mine === 'true',
  set: (value: boolean) => { void router.replace({ query: { ...route.query, mine: value ? 'true' : undefined } }) },
})
const platform = computed({
  get: () => findChannel(route.query.platform)?.id || '',
  set: (value: string) => { void router.replace({ query: { ...route.query, platform: value || undefined } }) },
})
const filters = computed(() => ({
  platform: platform.value || undefined,
  status: status.value || undefined, mine: mine.value ? 'true' : undefined,
  sku_id: typeof route.query.sku_id === 'string' ? route.query.sku_id : undefined,
  days: ['7', '30', '90'].includes(String(route.query.days)) ? Number(route.query.days) : undefined,
  outcome: ['approved', 'waiting'].includes(String(route.query.outcome)) ? String(route.query.outcome) : undefined,
}))
const filtered = computed(() => Object.values(filters.value).some(Boolean))
const list = useCollection<Task>('/tasks', 12, { ...filters.value }),
  showCreate = ref(false)
watch(
  () => route.query.new,
  (value) => {
    if (value === '1') {
      showCreate.value = true
      void router.replace({ query: { ...route.query, new: undefined } })
    }
  },
  { immediate: true },
)
watch(filters, (params, old) => {
  if (JSON.stringify(params) === JSON.stringify(old)) return
  Object.assign(list.params, params)
  void list.reload(true)
})
</script>
<template>
  <PageHeading title="生成任务" description="查看各任务的执行节点、生成结果和失败原因。">
    <button class="btn btn-primary" @click="showCreate = true">
      <AppIcon name="plus" :size="17" />
      新建任务
    </button>
  </PageHeading>
  <div class="section-toolbar">
    <div class="task-filters">
      <div class="status-filters" role="group" aria-label="常用任务状态">
        <button
          v-for="item in statuses"
          :key="item.id"
          :aria-pressed="status === item.id"
          @click="status = item.id"
        >{{ item.name }}</button>
      </div>
      <label class="sr-only" for="task-status">任务状态</label>
      <select id="task-status" v-model="status" class="select">
        <option v-for="item in statuses" :key="item.id" :value="item.id">{{ item.name }}</option>
      </select>
    </div>
    <button v-if="!list.error" class="btn btn-secondary btn-sm" :disabled="list.loading" @click="list.reload()">
      <AppIcon name="refresh" :size="16" />
      刷新
    </button>
  </div>
  <div class="row wrap task-scope mb-4">
    <select v-model="platform" aria-label="按平台筛选" class="select">
      <option value="">全部平台</option>
      <option v-for="item in channels" :key="item.id" :value="item.id">{{ item.name }}</option>
    </select>
    <label class="checkbox-label"><input v-model="mine" type="checkbox" />我负责的</label>
    <span v-if="filters.sku_id" class="tag">商品 · {{ list.items[0]?.sku_code || '指定商品' }}</span>
    <span v-if="filters.days" class="tag">近 {{ filters.days }} 天创建</span>
    <span v-if="filters.outcome" class="tag">{{ filters.outcome === 'approved' ? '人工已批准' : '待人工审核' }}</span>
    <button v-if="filtered" class="text-button" @click="router.replace('/tasks')">清除筛选</button>
  </div>
  <section class="panel">
    <PageState
      :loading="list.loading"
      :error="list.error"
      :error-code="list.errorCode"
      :empty="!list.items.length"
      :title="filtered ? '没有符合筛选条件的任务' : '还没有生成任务'"
      :description="filtered ? '切换状态或清除筛选，查看其他任务。' : '选择商品，创建文案、图片和视频生成任务。'"
      @retry="list.reload()"
    >
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>商品 / 任务</th>
              <th>平台与内容</th>
              <th>执行进度</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="task in list.items" :key="task.id">
              <td data-label="商品 / 任务" class="table-main">
                <strong>{{ task.sku_name || '未命名商品' }}</strong>
                <span v-if="task.is_selected" class="tag">团队当前版本</span>
                <small>{{ task.sku_code || task.sku_id }}</small>
                <details class="task-id">
                  <summary>任务 ID</summary>
                  <span>{{ task.id }}</span>
                </details>
              </td>
              <td data-label="平台与内容">
                <span class="platform-tag">{{ platformText(task.config?.platform || 'amazon') }}</span>
                <p v-if="task.config?.restored_from" class="subtle">历史副本</p>
                <p v-else-if="task.config?.revision" class="subtle">局部重做 · {{ revisionLabels[task.config.revision.target] }}</p>
                <p v-else class="subtle">英文文案 · 图片 · 视频</p>
              </td>
              <td data-label="执行进度">
                <StatusBadge :status="task.status" />
                <small v-if="stageName(task.current_node) && task.status !== 'completed'">
                  {{ stageName(task.current_node) }}
                </small>
              </td>
              <td data-label="创建时间" class="subtle">{{ dateText(task.create_time) }}</td>
              <td data-label="操作">
                <RouterLink :to="{ path: '/workbench/' + task.id, query: filters.outcome ? { tab: 'review' } : {} }" class="text-button">
                  {{ filters.outcome === 'waiting' ? '查看审核' : '打开工作台' }}
                  <AppIcon name="arrow-right" :size="15" />
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <PaginationBar
        :page="list.page"
        :size="list.size"
        :total="list.total"
        :loading="list.loading"
        @change="list.page = $event"
      />
    </PageState>
  </section>
  <TaskCreateDialog
    v-if="showCreate"
    v-model="showCreate"
    :initial-platform="findChannel(platform)?.id"
    @created="router.push(`/workbench/${$event}`)"
  />
</template>
<style scoped>
.task-scope { gap: 8px 18px; }
.task-scope .select { width: auto; min-width: 146px; }
.task-scope label, .task-scope button { min-height: 36px; }
.task-scope .tag { overflow-wrap: anywhere; max-width: 100%; }
</style>
