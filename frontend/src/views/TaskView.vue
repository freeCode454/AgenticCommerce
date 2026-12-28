<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCollection } from '@/composables/useCollection'
import type { Task } from '@/types'
import { dateText, platformText } from '@/utils/format'
import { stageName } from '@/config/workflow'
import PageHeading from '@/components/ui/PageHeading.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageState from '@/components/ui/PageState.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import TaskCreateDialog from '@/components/ui/TaskCreateDialog.vue'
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
  router = useRouter(),
  status = ref(statuses.find((s) => s.id === route.query.status)?.id || ''),
  list = useCollection<Task>('/tasks', 12, { status: status.value || undefined }),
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
watch(() => route.query.status, (value) => {
  status.value = statuses.find((s) => s.id === value)?.id || ''
})
watch(status, () => {
  list.params.status = status.value || undefined
  if (status.value !== (route.query.status || '')) {
    void router.replace({ query: { ...route.query, status: status.value || undefined } })
  }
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
    <button class="btn btn-secondary btn-sm" :disabled="list.loading" @click="list.reload()">
      <AppIcon name="refresh" :size="16" />
      刷新
    </button>
  </div>
  <section class="panel">
    <PageState
      :loading="list.loading"
      :error="list.error"
      :error-code="list.errorCode"
      :empty="!list.items.length"
      :title="status ? '没有符合筛选条件的任务' : '还没有生成任务'"
      :description="status ? '切换状态或清除筛选，查看其他任务。' : '选择商品，创建文案、图片和视频生成任务。'"
      @retry="list.reload()"
    >
      <template #action>
        <button v-if="status" class="btn btn-secondary" @click="status = ''">清除筛选</button>
        <button v-else class="btn btn-primary" @click="showCreate = true">创建生成任务</button>
      </template>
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
                <RouterLink :to="'/workbench/' + task.id" class="table-title">{{ task.sku_name || '未命名商品' }}</RouterLink>
                <small>{{ task.sku_code || task.sku_id }}</small>
                <details class="task-id">
                  <summary>任务 ID</summary>
                  <span>{{ task.id }}</span>
                </details>
              </td>
              <td data-label="平台与内容">
                <span class="platform-tag">{{ platformText(task.config?.platform) }}</span>
                <p class="subtle">英文文案 · 图片 · 视频</p>
              </td>
              <td data-label="执行进度">
                <StatusBadge :status="task.status" />
                <small v-if="stageName(task.current_node) && task.status !== 'completed'">
                  {{ stageName(task.current_node) }}
                </small>
              </td>
              <td data-label="创建时间" class="subtle">{{ dateText(task.create_time) }}</td>
              <td data-label="操作">
                <RouterLink :to="`/workbench/${task.id}`" class="text-button">
                  打开工作台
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
    @created="router.push(`/workbench/${$event}`)"
  />
</template>
