<script setup lang="ts">
import { ref } from 'vue'
import client from '@/api/client'
import { useCollection } from '@/composables/useCollection'
import { dateText, errorMessage, platformText } from '@/utils/format'
import type { ApiResponse, Report } from '@/types'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import ReviewResult from '@/components/ui/ReviewResult.vue'
import ChannelPicker from '@/components/ui/ChannelPicker.vue'
import type { Channel } from '@/config/channels'
const platform = ref<Channel>('amazon')
const list = useCollection<Report>('/compliance/reports', 12),
  open = ref(false),
  checking = ref(false),
  busy = ref(false),
  loading = ref(false),
  failure = ref(''),
  selected = ref<Report | null>(null),
  title = ref(''),
  content = ref('')
let request = 0
async function view(report: Report) {
  if (!report.id) return
  const seq = ++request
  selected.value = report
  open.value = true
  loading.value = true
  failure.value = ''
  try {
    const { data } = await client.get<ApiResponse<Report>>(`/compliance/reports/${report.id}`)
    if (seq === request) selected.value = data.data
  } catch (e) {
    if (seq === request) failure.value = errorMessage(e)
  } finally {
    if (seq === request) loading.value = false
  }
}
function start() {
  platform.value = 'amazon'
  title.value = ''
  content.value = ''
  failure.value = ''
  checking.value = true
}
async function check() {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    const { data } = await client.post<ApiResponse<Report>>('/compliance/check', {
      title: title.value.trim(),
      content: content.value.trim(),
      target_platform: platform.value,
    })
    selected.value = data.data
    checking.value = false
    open.value = true
    await list.reload(true)
  } catch (e) {
    failure.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <PageHeading
    title="审核中心"
    description="查看机器审核报告，跟进人工审核结果。"
  >
    <button class="btn btn-primary" @click="start">
      <AppIcon name="shield" :size="17" />
      检查一段文案
    </button>
  </PageHeading>
  <div class="notice mb-5">
    <AppIcon name="info" :size="17" />
    <span>机器审核通过后，商品负责人或企业管理员可以在工作台核对文案和素材，批准或驳回交付。</span>
  </div>
  <PageState
    :loading="list.loading"
    :error="list.error"
    :error-code="list.errorCode"
    :empty="!list.items.length"
    title="暂无审核报告"
    description="生成任务完成审核，或主动检查文案后，可在此查看结果。"
    icon="shield"
    @retry="list.reload()"
  >
    <div class="panel table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>商品 / 任务</th>
            <th>综合评分</th>
            <th>审核结果</th>
            <th>审核时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="report in list.items" :key="report.id">
            <td data-label="商品 / 任务">
              <strong>{{ report.sku_name || report.sku_code || '独立文案检查' }}</strong>
              <small><template v-if="report.platform">{{ platformText(report.platform) }} · </template>{{ report.task_id || report.id }}</small>
            </td>
            <td data-label="综合评分">
              <span class="score-value">{{ report.score }}</span>
              <span class="text-muted text-sm">/ 100</span>
            </td>
            <td data-label="审核结果">
              <StatusBadge
                :status="report.status || (report.passed ? 'passed' : 'rejected')"
              />
              <small v-if="report.passed && report.human_review">
                <StatusBadge :status="`human_${report.human_review.decision}`" />
              </small>
            </td>
            <td data-label="审核时间">{{ dateText(report.create_time) }}</td>
            <td data-label="操作">
              <div class="review-actions">
                <button class="text-button" @click="view(report)">
                  查看详情
                </button>
                <RouterLink
                  v-if="report.task_id"
                  class="text-button"
                  :to="'/workbench/' + report.task_id + '?tab=review'"
                >
                  前往审核<AppIcon name="arrow-right" :size="14" />
                </RouterLink>
              </div>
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
  <AppDialog v-model="open" title="审核详情" detail="shield">
    <template v-if="selected?.platform" #eyebrow><span class="subtle">{{ platformText(selected.platform) }}</span></template>
    <PageState :loading="loading" :error="failure" @retry="selected && view(selected)">
      <ReviewResult v-if="selected" :report="selected" />
    </PageState>
    <template v-if="selected?.task_id && !loading && !failure" #footer>
      <RouterLink
        class="btn btn-primary"
        :to="{ path: `/workbench/${selected.task_id}`, query: { tab: 'review' } }"
        @click="open = false"
      >
        打开关联工作台
      </RouterLink>
    </template>
  </AppDialog>
  <AppDialog
    v-model="checking"
    title="检查文案"
    description="使用当前服务端模型进行质量与合规检查。"
    :busy="busy"
  >
    <form id="compliance-check" class="form-stack" @submit.prevent="check">
      <p class="notice notice-warning">
        点击“开始检查”会调用 AI 模型，可能产生费用。
      </p>
      <ChannelPicker v-model="platform" :busy="busy" review />
      <p v-if="failure" class="notice notice-error" role="alert">
        {{ failure }}
      </p>
      <div class="form-group">
        <label for="review-title">商品标题</label>
        <input id="review-title" v-model="title" class="form-input" required :disabled="busy" />
      </div>
      <div class="form-group">
        <label for="review-content">待审核文案</label>
        <textarea
          id="review-content"
          v-model="content"
          class="form-textarea"
          rows="8"
          required
          :disabled="busy"
        />
      </div>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy" @click="checking = false">取消</button>
      <button class="btn btn-primary" type="submit" form="compliance-check" :disabled="busy">
        {{ busy ? '正在检查…' : '开始检查（可能产生费用）' }}
      </button>
    </template>
  </AppDialog>
</template>
