<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { resultTab, revisionLabels, taskSteps } from '@/config/workflow'
import client from '@/api/client'
import { useTaskWorkspace } from '@/composables/useTaskWorkspace'
import { createSubmissionKey } from '@/utils/submissionKey'
import { useUiStore } from '@/stores/ui'
import { useUserStore } from '@/stores/user'
import { dateText, errorMessage, fullCopy, platformText } from '@/utils/format'
import type { ApiResponse, Asset } from '@/types'
import { assetKind } from '@/utils/assetKind'
import AssetPreviewDialog from '@/components/ui/AssetPreviewDialog.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageState from '@/components/ui/PageState.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import NodeDetail from '@/components/workbench/NodeDetail.vue'
import RevisionDialog from '@/components/workbench/RevisionDialog.vue'
import VersionDialog from '@/components/workbench/VersionDialog.vue'
import { elapsedText, displayStatus, effectiveRecord, nodeAttempts, remoteStatuses, statusText, videoDuration } from '@/utils/nodeTrace'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import ReviewResult from '@/components/ui/ReviewResult.vue'
import DeliveryReviewActions from '@/components/ui/DeliveryReviewActions.vue'
const route = useRoute(),
  ui = useUiStore(),
  taskId = computed(() => String(route.params.taskId || ''))
const {
  detail,
  nodes,
  loading,
  refreshing,
  error,
  errorCode,
  connection,
  running,
  refresh,
  reconnectNow,
} = useTaskWorkspace(taskId)
const preview = ref<Asset | null>(null)
const user = useUserStore()
const canManage = computed(() => user.canManage(detail.value?.task))
const revision = computed(() => detail.value?.task.config?.revision)
const restored = computed(() => detail.value?.task.config?.restored_from)
const steps = computed(() => taskSteps(revision.value?.target, !!restored.value))
const comparing = ref(false)
const revising = ref(false)
const tab = ref('copy'),
  nodeOpen = ref(false),
  selected = ref(''),
  retrying = ref(false),
  canceling = ref(false)
const retryKey = createSubmissionKey()
watch([taskId, () => route.query.tab], () => {
  preview.value = null
  revising.value = false
  const initial = String(route.query.tab || '')
  tab.value = ['review', 'images', 'videos'].includes(initial) ? initial : 'copy'
}, { immediate: true })
function switchTab(event: KeyboardEvent) {
  const buttons = Array.from((event.currentTarget as HTMLElement).querySelectorAll('button'))
  const i = buttons.indexOf(event.target as HTMLButtonElement)
  if (i < 0) return
  const keys: Record<string, number> = {
    ArrowRight: (i + 1) % buttons.length,
    ArrowLeft: (i + buttons.length - 1) % buttons.length,
    Home: 0,
    End: buttons.length - 1,
  }
  const next = buttons[keys[event.key]]
  if (next) {
    event.preventDefault()
    next.focus()
    next.click()
  }
}
function previewAsset(asset: Asset) {
  preview.value = { ...asset, sku_name: detail.value?.task.sku_name || asset.sku_name }
}
const imageAssets = computed(
    () => detail.value?.assets.filter((asset) => asset.type === 'image') || [],
  ),
  videoAssets = computed(() => detail.value?.assets.filter((asset) => asset.type === 'video') || [])
const reviewReport = computed(() => detail.value?.compliance_report)
const stages = computed(() => steps.value.map((step) => {
  const attempts = nodeAttempts(nodes.value, step.key, reviewReport.value)
  const events = attempts[0]?.events || []
  const record = effectiveRecord(events)
  const duration = videoDuration(events) || (record?.elapsed_ms != null ? elapsedText(record.elapsed_ms) : '')
  const status = detail.value ? displayStatus(record, step.key, detail.value) : 'pending'
  const descriptor = status === 'failed' ? '查看失败原因' : statusText[status] || status
  return { ...step, status, descriptor, duration, count: attempts.length }
}))
const completed = computed(() => stages.value.filter((step) => step.status === 'success').length)
watch(taskId, () => {
  comparing.value = false
  nodeOpen.value = false
  selected.value = ''
})
const canRecoverReview = computed(() =>
  detail.value?.task.status === 'failed' && reviewReport.value?.status === 'review_error'
    && detail.value.review_media_complete,
)
async function retry() {
  if (retrying.value || running.value) return
  if (
    !(await ui.confirm(
      '重新执行这个任务',
      '本次会先留存已有文案，再按你当前选用的模型重新生成。未单独设置的用途沿用企业默认，可能再次产生模型费用。',
      '重新生成',
    ))
  )
    return
  retrying.value = true
  try {
    const { data } = await client.post<ApiResponse<{ status: string }>>(`/tasks/${taskId.value}/run`, undefined, {
      headers: { 'Idempotency-Key': retryKey.forPayload(taskId.value) },
    })
    retryKey.reset()
    ui.notify(
      ['pending', 'running', 'retrying'].includes(data.data.status)
        ? '已返回排队或执行中的请求'
        : '上次请求已经结束，请核对状态后再决定是否重新生成。',
      'info',
    )
    await refresh()
    reconnectNow()
  } catch (cause) {
    ui.notify(errorMessage(cause), 'error')
  } finally {
    retrying.value = false
  }
}
async function cancel() {
  const current = detail.value?.task
  if (!current || !running.value || canceling.value) return
  if (!(await ui.confirm(
    '取消本次生成',
    '取消后停止本地后续步骤。已经提交或正在提交给模型服务商的请求可能继续执行或产生费用。',
    '确认取消任务',
    true,
  ))) return
  canceling.value = true
  try {
    await client.post(`/tasks/${encodeURIComponent(current.id)}/cancel`, {
      execution_id: current.execution_id ?? null,
    })
    if (taskId.value === current.id) await refresh()
  } catch (cause) {
    ui.notify(errorMessage(cause), 'error')
  } finally {
    canceling.value = false
  }
}
function openNode(key: string) {
  selected.value = key
  nodeOpen.value = true
}
</script>
<template>
  <PageHeading
    title="生成工作台"
    :description="detail?.task.sku_name || '跟踪各节点的执行情况，核对生成结果。'"
  >
    <RouterLink to="/tasks" class="btn btn-secondary">
      <AppIcon name="arrow-left" :size="17" />
      返回任务
    </RouterLink>
  </PageHeading>
  <PageState
    :loading="loading"
    :error-code="errorCode"
    :error="!detail ? error : ''"
    :empty="!detail"
    title="没有找到任务"
    @retry="refresh"
  >
    <template v-if="detail">
      <div v-if="error" class="notice notice-warning" role="alert">
        <AppIcon name="warning" />
        <span>{{ error }} 当前展示上次成功获取的内容。</span>
        <button class="text-button" @click="refresh">重新加载</button>
      </div>
      <div class="workbench-summary">
        <div class="row wrap">
          <StatusBadge :status="detail.task.status" />
          <span class="platform-tag">{{ platformText(detail.task.config?.platform || 'amazon') }}</span>
          <span class="code-pill">{{ detail.task.sku_code || detail.task.id }}</span>
          <span v-if="revision" class="tag">局部重做 · {{ revisionLabels[revision.target] }}</span>
          <span v-if="restored" class="tag">历史副本</span>
          <span v-if="detail.task.is_selected" class="tag">团队当前版本</span>
          <span class="subtle">创建于 {{ dateText(detail.task.create_time) }}</span>
        </div>
        <div class="row wrap">
          <span class="connection-status">
            <AppIcon name="wifi" :size="16" />
            {{ connection }}
          </span>
          <button
            v-if="!['实时连接正常', '正在连接', '正在重新连接'].includes(connection)"
            class="text-button"
            @click="reconnectNow"
          >
            重新连接
          </button>
          <button v-if="!error" class="icon-button" aria-label="刷新任务" :disabled="refreshing" @click="refresh">
            <AppIcon name="refresh" :size="17" />
          </button>
          <button v-if="detail.task.sku_id" type="button" class="btn btn-secondary btn-sm"
            aria-haspopup="dialog" @click="comparing = true"><AppIcon name="layers" :size="16" />版本对比</button>
          <button v-if="canManage && running" class="btn btn-secondary btn-sm" :disabled="canceling" @click="cancel">
            {{ canceling ? '正在取消…' : '取消任务' }}
          </button>
          <button v-if="canManage && !running && detail.revision_options?.targets.length" type="button"
            class="btn btn-primary btn-sm" :disabled="!!error || retrying || refreshing" aria-haspopup="dialog" @click="revising = true">
            <AppIcon name="spark" :size="16" />局部重做
          </button>
          <button
            v-if="canManage && !revision && !restored && ((['failed', 'canceled'].includes(detail.task.status) && !canRecoverReview) || reviewReport?.human_review?.decision === 'rejected'
              || (detail.task.status === 'review_required' && !detail.review_media_complete))"
            class="btn btn-secondary btn-sm"
            :disabled="retrying || canceling"
            @click="retry"
          >
            <span v-if="retrying" class="spinner" />
            {{ detail.revision_options?.targets.length ? '全部重新生成' : '重新生成' }}
          </button>
        </div>
      </div>
      <div v-if="restored" class="notice">
        <AppIcon name="info" />
        <span>此副本沿用历史文案和素材，来源任务已保留。恢复时未调用模型。</span>
        <button v-if="detail.task.status === 'review_required' && tab !== 'review'" class="text-button" @click="tab = 'review'">前往审核</button>
        <RouterLink :to="'/workbench/' + restored.task_id" class="text-button">查看来源任务</RouterLink>
      </div>
      <div v-if="revision" class="notice">
        <AppIcon name="info" />
        <span>本次只重做{{ revisionLabels[revision.target] }}并重新审核，其他内容沿用原任务。{{ !running && !detail.copy ? '可返回原任务重新选择。' : '' }}</span>
        <RouterLink :to="{ path: '/workbench/' + revision.source_task_id, query: { tab } }" class="text-button">查看原任务</RouterLink>
      </div>
      <div v-if="canManage && detail.revision_options?.reason" class="notice">
        <AppIcon name="info" /><span>暂时无法局部重做。{{ detail.revision_options.reason }}</span>
      </div>
      <div v-if="!canManage" class="notice">你可以查看这件商品的进度与成果。如需编辑或审核，请联系企业管理员将你设为负责人。</div>
      <div v-if="detail.task.status === 'canceled'" class="notice">
        <AppIcon name="info" />
        <span>{{ detail.task.error_message || '已停止本地后续步骤。' }}</span>
      </div>
      <div v-if="detail.task.status === 'failed'" class="notice notice-danger">
        <AppIcon name="warning" />
        <span>
          {{
            detail.task.error_message ||
            '任务执行失败。请查看失败节点的执行记录，检查模型配置或重试。'
          }}
        </span>
        <button v-if="canRecoverReview && tab !== 'review'" class="text-button" @click="tab = 'review'">前往审核</button>
      </div>
      <div v-if="detail.task.status === 'review_required' && tab !== 'review' && !restored" class="notice notice-warning">
        <AppIcon name="info" />
        <span>文案待重新审核。可以在审核标签重审文案并复用本轮素材。</span>
        <button class="text-button" @click="tab = 'review'">前往审核</button>
      </div>
      <div v-if="detail.task.status === 'pending'" class="notice">
        <AppIcon name="clock" />
        <span>任务已保存，正在排队。尚未开始的任务会在服务恢复后继续执行。</span>
      </div>
      <div v-else-if="running" class="notice">
        <AppIcon name="clock" />
        <span>
          创作仍在执行中，已记录 {{ completed }} / {{ steps.length }}
          个节点完成状态。{{ revision ? '本次不自动重试。' : '图片与视频生成可能需要较长时间。' }}
        </span>
      </div>
      <section
        v-if="detail.remote_jobs?.length"
        class="panel remote-video mb-5"
        aria-label="远端视频任务"
      >
        <h2>视频生成状态</h2>
        <p v-if="running && detail.task.next_poll_at" class="subtle">
          视频已提交，服务恢复后会继续查询已有任务，跳过文案和图片生成。 下次查询：{{
            dateText(detail.task.next_poll_at)
          }}
        </p>
        <p class="subtle">视频费用尚未从厂商账单核实，未计入当前费用合计。</p>
        <p v-if="detail.task.status === 'canceled'" class="subtle">
          下方保留远端任务的最后记录，可用远端 ID 核对厂商状态和费用。
        </p>
        <div v-for="job in detail.remote_jobs" :key="job.id" class="remote-job">
          <div class="row wrap">
            <span>第 {{ job.round }} 轮 · {{ job.model }}</span>
            <span class="tag">{{ remoteStatuses[job.status] || '查询状态待核实' }}</span>
          </div>
          <p v-if="job.error_message" class="form-error" role="status">{{ job.error_message }}</p>
          <details v-if="job.remote_id">
            <summary>核对厂商任务</summary>
            <p class="break-word">任务 ID：{{ job.remote_id }}</p>
            <p class="subtle">如需核对生成结果或费用，可使用此 ID 在厂商控制台查询。</p>
          </details>
        </div>
      </section>
      <div class="workbench-layout">
        <aside class="node-list">
          <h2>创作流程 <span>{{ completed }} / {{ steps.length }} 已完成</span></h2>
          <button
            v-for="(step, index) in stages"
            :key="step.key"
            class="node-button"
            type="button"
            aria-haspopup="dialog"
            :aria-expanded="nodeOpen && step.key === selected"
            :title="'查看' + step.name + '的执行日志、输入与输出'"
            :class="{
              'node-current': step.status === 'running',
              'node-complete': step.status === 'success',
              'node-failed': step.status === 'failed',
            }"
            @click="openNode(step.key)"
          >
            <span>
              <AppIcon v-if="step.status === 'success'" name="check" :size="15" />
              <AppIcon v-else-if="step.status === 'failed'" name="close" :size="15" />
              <AppIcon v-else-if="step.status === 'running'" name="clock" :size="15" />
              <template v-else>{{ index + 1 }}</template>
            </span>
            <span>
              <strong>{{ step.name }}<span v-if="step.count > 1" class="stage-count">{{ step.count }} 条</span></strong>
              <small>
                {{ step.descriptor }}
                <template v-if="step.status === 'success' && step.duration">
                  · {{ step.duration }}
                </template>
              </small>
            </span>
            <AppIcon name="chevron-right" :size="15" />
          </button>
        </aside>
        <section class="panel">
          <div class="result-tabs" role="tablist" aria-label="生成产物" @keydown="switchTab">
            <button
              v-for="item in [
                { key: 'copy', name: '文案', icon: 'file' },
                { key: 'images', name: '图片', icon: 'image' },
                { key: 'videos', name: '视频', icon: 'video' },
                { key: 'review', name: '审核', icon: 'shield' },
              ]"
              :key="item.key"
              role="tab"
              :id="'result-' + item.key"
              aria-controls="task-result"
              :tabindex="tab === item.key ? 0 : -1"
              :aria-selected="tab === item.key"
              :class="{ active: tab === item.key }"
              @click="tab = item.key"
            >
              <AppIcon :name="item.icon" :size="16" />
              {{ item.name }}
            </button>
          </div>
          <div id="task-result" class="result-body" role="tabpanel" tabindex="0" :aria-labelledby="'result-' + tab">
            <template v-if="tab === 'copy'">
              <template v-if="detail.copy">
                <div class="row between wrap">
                  <span class="tag">英文文案{{ revision && resultTab(revision.target) !== 'copy' ? ' · 沿用' : '' }}</span>
                  <button class="text-button" @click="ui.copy(fullCopy(detail.copy))">
                    <AppIcon name="copy" :size="16" />
                    复制文案
                  </button>
                </div>
                <h2 class="spaced">{{ detail.copy.title }}</h2>
                <h3>核心卖点</h3>
                <ul class="bullets">
                  <li v-for="(bullet, index) in detail.copy.bullets" :key="index">
                    {{ bullet }}
                  </li>
                </ul>
                <h3>商品描述</h3>
                <p class="prose">{{ detail.copy.description || '暂无描述' }}</p>
                <h3>关键词</h3>
                <div class="chip-list">
                  <span v-for="word in detail.copy.keywords" :key="word" class="tag">
                    {{ word }}
                  </span>
                </div>
                <p v-if="canManage && detail.task.is_selected" class="subtle spaced">已采用的版本受保护。可在版本对比中恢复为副本，再编辑文案。</p>
                <RouterLink v-else-if="canManage" :to="`/copies?task_id=${taskId}`" class="btn btn-secondary spaced">
                  <AppIcon name="edit" :size="16" />
                  到文案库编辑
                </RouterLink>
              </template>
              <PageState
                v-else
                empty
                :title="running ? '文案还在路上' : '本次没有生成文案'"
                :description="running ? '文案节点完成并保存后，会显示在这里。' : '请查看创作流程中的执行记录。'"
                icon="file"
              />
            </template>
            <template v-else-if="tab === 'images'">
              <div v-if="imageAssets.length" class="media-grid">
                <article v-for="asset in imageAssets" :key="asset.id" class="media-card">
                  <div class="media-open">
                    <MediaPreview :src="asset.url" :alt="detail.task.sku_name || '生成图片'" />
                  </div>
                  <div class="media-card-body">
                    <button class="text-button" @click="previewAsset(asset)">
                      {{ assetKind(asset) }}<AppIcon name="external" :size="15" />
                    </button>
                    <span v-if="asset.meta?.reused_asset_id" class="subtle">沿用</span>
                    <span v-else-if="revision" class="tag">本次生成</span>
                    <span v-if="asset.is_mock" class="status-badge status-warning">模拟素材</span>
                  </div>
                </article>
              </div>
              <PageState
                v-else
                empty
                title="还没有生成图片"
                description="图片节点完成并保存后，会显示在这里。"
                icon="image"
              />
            </template>
            <template v-else-if="tab === 'videos'">
              <div v-if="videoAssets.length" class="stack">
                <article v-for="asset in videoAssets" :key="asset.id" class="media-card">
                  <MediaPreview :src="asset.url" type="video" :controls="true" alt="生成视频" />
                  <div class="media-card-body">
                    <h3>商品视频</h3>
                    <span v-if="asset.meta?.reused_asset_id" class="subtle">沿用</span>
                    <span v-if="asset.is_mock" class="status-badge status-warning">模拟素材</span>
                  </div>
                </article>
              </div>
              <PageState
                v-else
                empty
                title="还没有生成视频"
                description="视频节点完成并保存后，可在这里播放。"
                icon="video"
              />
            </template>
            <template v-else>
              <ReviewResult v-if="reviewReport" :report="reviewReport" />
              <PageState
                v-else
                empty
                :title="restored ? '副本待重新审核' : '审核报告尚未生成'"
                :description="restored ? '副本不沿用原审核结论。请先核对内容，再发起文案审核。' : '审核节点执行后，会显示真实评分及改进建议。'"
                icon="shield"
              />
              <DeliveryReviewActions v-if="canManage" :key="detail.task.id" :detail="detail" @changed="refresh" />
              <RouterLink
                v-if="detail.task.status === 'completed'"
                :to="{ path: '/packages', query: { task_id: detail.task.id } }"
                class="btn btn-secondary spaced"
              >
                查看交付清单
                <AppIcon name="arrow-right" :size="16" />
              </RouterLink>
            </template>
          </div>
        </section>
      </div>
    </template>
  </PageState>
  <AssetPreviewDialog v-if="preview" :selected="preview" @close="preview = null" />
  <RevisionDialog v-if="detail && canManage" :key="detail.task.id" v-model="revising" :detail="detail" :tab="tab" />
  <VersionDialog v-if="detail && comparing" :task="detail.task" :can-manage="canManage"
    @close="comparing = false" @changed="refresh" />
  <NodeDetail v-if="detail" v-model="nodeOpen" v-model:selected="selected"
    :detail="detail" :nodes="nodes" :refreshing="refreshing" :error="error" @refresh="refresh" @preview="previewAsset" />
</template>

<style scoped>
.node-button:hover, .node-button[aria-expanded=true] { background: var(--primary-light); }
.node-button:hover > .app-icon { color: var(--primary-hover); }
.node-button strong { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.stage-count { font-size: 12px; font-weight: 500; color: var(--primary-hover); }
@media (prefers-reduced-motion: no-preference) {
  .node-button > .app-icon { transition: transform 150ms; }
  .node-button:hover > .app-icon { transform: translateX(2px); }
}
@media (max-width: 767px) {
  .node-button { min-height: 72px; align-items: flex-start; }
  .node-button strong { gap: 3px; }
  .node-button small { overflow-wrap: anywhere; }
}
.remote-video {
  padding: 15px 22px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.remote-video h2 { font-size: 15px; }
.remote-video > p { margin-top: 4px; }
.remote-job {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  border-top: 1px solid var(--border);
  margin-top: 10px;
  padding-top: 10px;
  font-size: 13px;
}
.remote-job details[open], .remote-job .form-error { flex-basis: 100%; }
.remote-job summary { color: var(--primary-hover); cursor: pointer; }
.remote-job .form-error { margin: 0; }
</style>
