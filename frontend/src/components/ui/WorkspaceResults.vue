<script setup lang="ts">
import { computed } from 'vue'
import { moneyText, numberText } from '@/utils/format'
import type { WorkspaceResults } from '@/types'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ results: WorkspaceResults }>()
const links = computed(() => [
  { title: '人工已批准', value: props.results.approved, query: { outcome: 'approved' }, tone: 'approved' },
  { title: '待人工审核', value: props.results.waiting, query: { outcome: 'waiting' }, tone: 'waiting' },
  { title: '执行失败', value: props.results.failed, query: { status: 'failed' }, tone: 'failed' },
])
</script>

<template>
  <section class="panel results mb-5" aria-label="企业产出">
    <h2>近 {{ results.days }} 天的企业产出</h2>
    <p class="subtle">按任务创建时间统计，采用当前轮次的最新审核结论。点击数量可查看对应任务。</p>
    <div v-if="results.tasks" class="summary">
      <div class="highlight">
        <strong>{{ numberText(results.approved_products) }}</strong> 件商品已有获批内容
        <p>共 {{ numberText(results.tasks) }} 个任务 · 已记录预估费用 {{ moneyText(results.cost) }}</p>
      </div>
      <div v-for="item in links" :key="item.tone" :class="item.tone">
        <span>{{ item.title }}</span>
        <RouterLink v-if="item.value" :to="{ path: '/tasks', query: { days: results.days, ...item.query } }"
          :aria-label="item.title + ' ' + item.value + ' 个任务'">
          {{ numberText(item.value) }} <AppIcon name="arrow-right" :size="16" />
        </RouterLink>
        <b v-else>0</b>
      </div>
    </div>
    <p v-else class="empty-period">近 {{ results.days }} 天还没有创建生成任务。</p>
    <template v-if="results.products.length">
      <h3>已记录费用最高的商品 <small>最多 5 件</small></h3>
      <RouterLink v-for="p in results.products" :key="p.sku_id" class="product-line"
        :to="{ path: '/tasks', query: { sku_id: p.sku_id, days: results.days } }">
        <span><strong>{{ p.name || '已移除的商品' }}</strong><span class="subtle">{{ p.code || p.sku_id }}</span></span>
        <span class="subtle">{{ p.tasks }} 次任务 · {{ p.approved }} 已批准 · {{ p.waiting }} 待审核 · {{ p.failed }} 失败</span>
        <strong>{{ moneyText(p.cost) }} <AppIcon name="arrow-right" :size="15" /></strong>
      </RouterLink>
    </template>
    <p v-if="results.unreported" class="field-hint">本期有 {{ results.unreported }} 个视频任务未反馈费用，未计入预估费用。</p>
  </section>
</template>
<style scoped>
.results { padding: 22px; }
h2 { font-size: 18px; margin-bottom: 4px; }
h3 { font-size: 15px; margin: 22px 0 10px; }
small { margin-left: 6px; color: var(--text-muted); font-size: 12px; font-weight: 400; }
.summary { display: grid; grid-template-columns: 2.4fr repeat(3, 1fr); gap: 16px; align-items: center; margin-top: 18px; }
.summary > div { min-width: 0; padding-left: 18px; border-left: 1px solid var(--border); overflow-wrap: anywhere; }
.summary .highlight, .empty-period { padding: 16px 20px; background: var(--surface-blue); border-radius: 12px; border: 0; }
.highlight p { font-size: 13px; color: var(--text-muted); margin-top: 6px; }
.highlight strong, .summary a, .summary b { font-size: 24px; font-weight: 650; font-variant-numeric: tabular-nums; }
.highlight strong { color: var(--primary-hover); margin-right: 4px; }
.summary a, .summary b { display: flex; width: fit-content; gap: 10px; align-items: center; min-height: 44px; }
.summary a:hover { text-decoration: underline; }
.approved a { color: var(--success); }
.waiting a { color: var(--warning); }
.failed a { color: var(--danger); }
.product-line { display: grid; align-items: center; grid-template-columns: minmax(0, 1fr) 1fr auto; gap: 14px; border-top: 1px solid var(--border); padding: 13px 0; overflow-wrap: anywhere; }
.product-line:hover { background: var(--surface-blue); }
.product-line .subtle { font-size: 13px; display: block; }
.product-line > strong { color: var(--primary-hover); display: flex; align-items: center; gap: 6px; }
.empty-period { margin-top: 12px; }
@media (max-width: 1120px) {
  .summary { grid-template-columns: repeat(3, minmax(0,1fr)); }
  .summary .highlight { grid-column: 1 / -1; }
}
@media (max-width: 700px) {
  .results { padding: 16px; }
  .summary { gap: 14px 8px; font-size: 13px; }
  .summary > div { padding: 0; border: 0; }
  .summary a, .summary b { font-size: 21px; gap: 4px; }
  .product-line { grid-template-columns: minmax(0,1fr) minmax(0,auto); gap: 8px; }
  .product-line > .subtle { grid-column: 1 / -1; grid-row: 2; }
}
</style>
