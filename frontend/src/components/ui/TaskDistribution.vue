<script setup lang="ts">
import { computed } from 'vue'
import type { Task } from '@/types'

const props = defineProps<{ tasks: Task[] }>()
const summary = computed(() => {
  const groups = [
    { name: '已完成', keys: ['completed'], color: 'var(--success)' },
    { name: '进行中', keys: ['running', 'retrying'], color: 'var(--primary)' },
    { name: '待处理', keys: ['pending'], color: '#f6b248' },
    { name: '待重新审核', keys: ['review_required'], color: '#d68b1e' },
    { name: '执行失败', keys: ['failed'], color: 'var(--danger)' },
    { name: '已取消', keys: ['canceled'], color: '#98a8bd' },
    { name: '其他', keys: [], color: '#8695b4' },
  ]
  const counts = groups.map((group) => ({ ...group, count: 0 }))
  for (const task of props.tasks) {
    const group = counts.find(({ keys }) => keys.includes(task.status)) ?? counts[counts.length - 1]
    group.count++
  }
  return counts.filter(({ count }) => count)
})
</script>
<template>
  <section class="distribution" aria-label="最近任务的状态分布">
    <span>最近 {{ tasks.length }} 条</span>
    <ul>
      <li v-for="item in summary" :key="item.name">
        <i :style="{ background: item.color }" />
        {{ item.name }} <b>{{ item.count }}</b>
      </li>
    </ul>
  </section>
</template>
