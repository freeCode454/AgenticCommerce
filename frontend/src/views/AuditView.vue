<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useResource } from '@/composables/useResource'
import { useCollection } from '@/composables/useCollection'
import { dateText, moneyText, numberText, outputText } from '@/utils/format'
import type { CostSummary, OperationLog, WorkspaceResults as Results } from '@/types'
import WorkspaceResults from '@/components/ui/WorkspaceResults.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
const route = useRoute(), router = useRouter()
const period = ref(['7', '30', '90'].includes(String(route.query.days)) ? Number(route.query.days) : 30)
const results = useResource<Results>(() => '/audit/results?days=' + period.value)
watch(period, days => {
  void router.replace({ query: { ...route.query, days: days === 30 ? undefined : String(days) } })
  void results.reload()
})
const { data: cost, loading, error, errorCode, reload } = useResource<CostSummary>('/audit/costs'),
  list = useCollection<OperationLog>('/audit/logs', 10, { action: '' }),
  selected = ref<OperationLog | null>(null),
  open = ref(false)
function refresh() {
  void results.reload()
  void reload()
  void list.reload()
}
function viewRecord(record: OperationLog) {
  selected.value = record
  open.value = true
}
</script>
<template>
  <PageHeading
    title="用量与费用"
    description="查看企业实际产出、模型用量和操作记录。"
  >
    <select class="select" aria-label="产出统计周期" v-model.number="period">
      <option v-for="days in [7, 30, 90]" :key="days" :value="days">近 {{ days }} 天</option>
    </select>
    <button class="btn btn-secondary" :disabled="loading || list.loading || results.loading.value" @click="refresh">
      <AppIcon name="refresh" :size="16" />
      刷新数据
    </button>
  </PageHeading>
  <PageState :loading="results.loading.value" :error="results.error.value" :error-code="results.errorCode.value" :show-retry="false">
    <WorkspaceResults v-if="results.data.value" :results="results.data.value" />
  </PageState>
  <h2 class="content-title mb-4">累计模型用量</h2>
  <PageState :loading="loading" :error="error" :error-code="errorCode" :show-retry="false">
    <div class="metrics-grid">
      <article class="metric metric-cost">
        <div class="metric-top">
          预估费用 · USD
          <AppIcon name="chart" :size="18" />
        </div>
        <div class="metric-number">{{ moneyText(cost?.total_cost_usd) }}</div>
        <p>任务节点累计记录的费用估算</p>
      </article>
      <article class="metric">
        <div class="metric-top">
          节点执行记录
          <AppIcon name="layers" :size="18" />
        </div>
        <div class="metric-number">{{ numberText(cost?.total_runs) }}</div>
        <p>包含重试产生的执行记录</p>
      </article>
      <article class="metric">
        <div class="metric-top">
          输入 Tokens
          <AppIcon name="arrow-right" :size="18" />
        </div>
        <div class="metric-number">
          {{ numberText(cost?.total_prompt_tokens) }}
        </div>
        <p>模型记录的输入用量</p>
      </article>
      <article class="metric">
        <div class="metric-top">
          输出 Tokens
          <AppIcon name="file" :size="18" />
        </div>
        <div class="metric-number">
          {{ numberText(cost?.total_completion_tokens) }}
        </div>
        <p>累计 Tokens {{ numberText(cost?.total_tokens) }}</p>
      </article>
    </div>
  </PageState>
  <div class="notice mb-5">
    <AppIcon name="info" :size="18" />
    <span>费用为执行记录的预估汇总，最终账单以模型服务商为准。当前尚无可靠的分模型费用明细。</span>
  </div>
  <div v-if="cost?.unreported_video_jobs" class="notice notice-warning mb-5">
    <AppIcon name="info" :size="18" />
    <span>
      {{
        cost.unreported_video_jobs
      }}
      个视频任务尚无可靠费用数据，费用合计未包含这些任务，请以厂商账单为准。
    </span>
  </div>
  <div class="section-heading">
    <div>
      <h2>操作记录</h2>
      <p>查看当前工作空间中的业务操作。</p>
    </div>
  </div>
  <form class="toolbar" @submit.prevent="list.reload(true)">
    <div class="filter-group">
      <label for="audit-action">操作类型</label>
      <input
        id="audit-action"
        v-model="list.params.action"
        class="form-input"
        placeholder="输入完整操作类型，如 create_task"
      />
    </div>
    <button class="btn btn-secondary" :disabled="list.loading">应用筛选</button>
  </form>
  <PageState
    :loading="list.loading"
    :show-retry="false"
    :error="list.error"
    :error-code="list.errorCode"
    :empty="!list.items.length"
    title="暂无操作记录"
    description="当前工作空间的业务操作记录会显示在这里。"
    icon="file"
    @retry="list.reload()"
  >
    <div class="panel table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>操作人</th>
            <th>操作</th>
            <th>对象</th>
            <th>时间</th>
            <th>详情</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="log in list.items" :key="log.id">
            <td data-label="操作人">{{ log.user_name || log.user_id || '未记录' }}</td>
            <td data-label="操作">
              <span class="code-pill">{{ log.action }}</span>
            </td>
            <td data-label="对象">
              {{ log.target_type || '—' }}
              <small>{{ log.target_id }}</small>
            </td>
            <td data-label="时间">{{ dateText(log.create_time) }}</td>
            <td data-label="详情">
              <button class="text-button" @click="viewRecord(log)">
                查看详情
                <AppIcon name="arrow-right" :size="14" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </PageState>
  <PaginationBar
    :page="list.page"
    @change="list.page = $event"
    :total="list.total"
    :size="list.size"
    :loading="list.loading"
    :has-more="list.hasMore"
  />
  <AppDialog v-model="open" title="操作详情" detail="clock">
    <template v-if="selected">
      <dl class="details-list">
        <div>
          <dt>操作人</dt>
          <dd>{{ selected.user_name || selected.user_id || '未记录' }}</dd>
        </div>
        <div>
          <dt>操作类型</dt>
          <dd>{{ selected.action }}</dd>
        </div>
        <div>
          <dt>时间</dt>
          <dd>{{ dateText(selected.create_time) }}</dd>
        </div>
        <div>
          <dt>对象 ID</dt>
          <dd>{{ selected.target_id || '—' }}</dd>
        </div>
      </dl>
      <pre class="detail-json mt-5">{{ outputText(selected.detail) }}</pre>
    </template>
  </AppDialog>
</template>
