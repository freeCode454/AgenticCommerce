<script setup lang="ts">
import { computed } from 'vue'
import type { Task } from '@/types'

const props = defineProps<{ tasks: Task[]; loading: boolean; error: boolean }>()
const summary = computed(() => {
  const groups = [
    { name: '已完成', keys: ['completed'], color: 'var(--primary)' },
    { name: '进行中', keys: ['running', 'retrying'], color: '#12b8af' },
    { name: '待处理', keys: ['pending', 'review_required'], color: '#f6b248' },
    { name: '执行失败', keys: ['failed'], color: '#fa7b76' },
    { name: '已取消', keys: ['canceled'], color: '#98a8bd' },
    { name: '其他', keys: [], color: '#8695b4' },
  ]
  let start = 0
  return groups.map((group) => {
    const count = group.keys.length
      ? props.tasks.filter((task) => group.keys.includes(task.status)).length
      : props.tasks.length - start
    const offset = start
    start += count
    return { ...group, count, offset }
  }).filter((group, i) => i < 4 || group.count)
})
</script>
<template>
  <section class="panel distribution" aria-label="最近任务的状态分布">
    <header>
      <h2>任务分布</h2>
      <span v-if="!error && !loading && tasks.length" class="subtle">最近 {{ tasks.length }} 条</span>
    </header>
    <div v-if="loading || error || !tasks.length" class="distribution-empty muted">
      {{ loading ? '正在统计…' : error ? '暂不可用' : '创建任务后可查看状态分布' }}
    </div>
    <div v-else class="distribution-body">
      <div class="donut">
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle
            v-for="item in summary.filter((s) => s.count)"
            :key="item.name"
            cx="50" cy="50" r="42" fill="none" stroke-width="11"
            :stroke="item.color" :pathLength="tasks.length"
            :stroke-dasharray="(item.count === tasks.length ? item.count : item.count - tasks.length * 0.009) + ' ' + tasks.length"
            :stroke-dashoffset="-item.offset"
          />
        </svg>
        <strong>{{ tasks.length }}</strong>
        <span>任务数</span>
      </div>
      <ul>
        <li v-for="item in summary" :key="item.name">
          <i :style="{ background: item.color }" />
          {{ item.name }}
          <b>{{ item.count }}</b>
        </li>
      </ul>
    </div>
  </section>
</template>
