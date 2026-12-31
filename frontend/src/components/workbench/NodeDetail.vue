<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { taskSteps } from '@/config/workflow'
import type { Asset, NodeRun, TaskDetail } from '@/types'
import { assetKind } from '@/utils/assetKind'
import { archivePath } from '@/utils/archive'
import { moneyText, outputText } from '@/utils/format'
import {
  attemptInput, attemptOutput, displayStatus, effectiveRecord, elapsedText, eventLabel,
  fields, modelText, nodeAttempts, present, remoteStatuses, statusText, timestamp, traceMedia, videoDuration,
} from '@/utils/nodeTrace'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import TraceValue from './TraceValue.vue'
import AnalysisReport from './AnalysisReport.vue'
import { analysisText, analysisTokens, reportSources } from '@/utils/analysisReport'

const props = defineProps<{
  modelValue: boolean
  selected: string
  detail: TaskDetail
  nodes: NodeRun[]
  refreshing: boolean
  error: string
}>()
const emit = defineEmits<{
  'update:modelValue': [open: boolean]
  'update:selected': [key: string]
  refresh: []
  preview: [asset: Asset]
}>()

const tabs = [
  { id: 'log', name: '执行日志' }, { id: 'input', name: '输入' },
  { id: 'output', name: '输出' }, { id: 'raw', name: '原始记录' },
] as const
type Tab = (typeof tabs)[number]['id']
const tab = ref<Tab>('log')
const panel = ref<HTMLElement>()
const tabList = ref<HTMLElement>()
const selection = ref('')
const copyState = ref('')
const steps = computed(() => taskSteps(props.detail.task.config?.revision?.target, !!props.detail.task.config?.restored_from))
const index = computed(() => Math.max(0, steps.value.findIndex((item) => item.key === props.selected)))
const step = computed(() => steps.value[index.value])
const attempts = computed(() => nodeAttempts(props.nodes, step.value.key, props.detail.compliance_report))
const active = computed(() => attempts.value.find((a) => a.id === selection.value) || attempts.value[0])
const events = computed(() => active.value?.events || [])
const result = computed(() => effectiveRecord(events.value))
const status = computed(() => displayStatus(result.value, step.value.key, props.detail))
const input = computed(() => attemptInput(events.value))
const output = computed(() => attemptOutput(result.value))
const payload = computed(() => fields(output.value))
const analysis = computed(() => {
  const value = payload.value.analysis_text
  return step.value.key === 'requirement_analyzer' && typeof value === 'string' ? value.trim() : ''
})
const reportText = computed(() => analysisText(analysisTokens(analysis.value)).trim().replace(/\n{3,}/g, '\n\n'))
const showingReport = computed(() => tab.value === 'output' && !!analysis.value)
const evidence = computed(() => reportSources(payload.value))
const priorAnalysis = computed(() => {
  // A later retry may produce a different analysis. Only match snapshots that
  // precede the current attempt and have the same text and execution.
  const start = props.nodes.indexOf(events.value[0])
  if (start < 0) return []
  return props.nodes.slice(0, start).reverse()
    .filter(row => row.node_name === 'requirement_analyzer' && row.status === 'success'
      && row.execution_id === events.value[0].execution_id)
    .map(row => fields(row.output_data))
})
function linkedEvidence(text: string) {
  return reportSources(priorAnalysis.value.find(data =>
    typeof data.analysis_text === 'string' && data.analysis_text.trim() === text.trim()) ?? {})
}
const reportInfo = computed(() => {
  const info = { ...payload.value }
  delete info.analysis_text
  delete info.rag_sources
  return info
})
const provider = computed(() => modelText(events.value, result.value))
const signal = computed(() => props.detail.task.current_node === step.value.key)
const failure = computed(() => {
  if (status.value !== 'failed' && status.value !== 'canceled') return ''
  const data = payload.value
  const violations = Array.isArray(data.violations) ? data.violations.filter((v) => typeof v === 'string') : []
  if (data.status === 'outdated') return '送审后文案有变动，这次审核结果已失效。'
  return [data.error_message, data.error, violations.join('；'),
    signal.value && active.value === attempts.value[0] ? props.detail.task.error_message : null,
  ].find((v): v is string => typeof v === 'string' && !!v) || (status.value === 'canceled'
    ? '任务已取消，未收到节点结果。' : '这次执行没有记录具体失败原因。')
})
const isVideo = computed(() => step.value.key === 'video_generator')
const generationIndex = computed(() => {
  const retry = fields(input.value).retry_count
  if (typeof retry === 'number') return retry
  return active.value ? attempts.value.length - 1 - attempts.value.indexOf(active.value) : -1
})
const media = computed(() => active.value === attempts.value[0]
  ? traceMedia(props.detail, result.value, generationIndex.value) : [])
const remote = computed(() => {
  if (!isVideo.value || !active.value) return
  return props.detail.remote_jobs?.find((job) => job.round === generationIndex.value + 1)
})
const billingUnknown = computed(() => isVideo.value && (
  remote.value?.billing_status === 'not_reported' || fields(payload.value.meta).billing_status === 'not_reported'
))
const measured = computed(() => {
  const row = result.value
  if (!row || row.status === 'running') return
  // Older outer error events contain default zeros rather than model usage or timing.
  if (row.status === 'failed' && fields(row.output_data).error_message && !present(row.input_data)
    && !row.elapsed_ms && !row.cost && !row.prompt_tokens && !row.completion_tokens) return
  return row
})
const duration = computed(() => videoDuration(events.value))
const raw = computed(() => ({
  task_id: props.detail.task.id, execution_id: props.detail.task.execution_id,
  node_name: result.value?.node_name ?? step.value.key, events: events.value,
}))
const currentValue = computed(() => tab.value === 'input' ? input.value : tab.value === 'output' ? output.value : raw.value)
const emptyText = computed(() => {
  if (tab.value === 'input') return '本次执行未保存输入。'
  if (status.value === 'running') return '正在处理，结果写入后会自动显示。'
  if (status.value === 'failed') return '未生成可用的输出，请在执行日志中查看失败原因。'
  return '本次执行未保存输出。'
})
const summary = computed(() => {
  const data = payload.value
  if (!present(data) || result.value?.status !== 'success') return ''
  switch (step.value.key) {
    case 'orchestrator': return [data.sku_name, data.sku_code].filter(Boolean).join(' · ')
    case 'requirement_analyzer': return analysis.value
      ? [reportText.value.split('\n')[0].slice(0, 72), evidence.value.note].join(' · ') : ''
    case 'creative_planner': return typeof data.title === 'string' ? data.title : ''
    case 'visual_designer': return typeof fields(data.prompts).main_image === 'string'
      ? '主图 · ' + fields(data.prompts).main_image : ''
    case 'image_generator': return typeof data.image_count === 'number' ? '已记录 ' + data.image_count + ' 张图片' : ''
    case 'video_generator': return [data.duration && data.duration + ' 秒', data.aspect_ratio, fields(data.meta).model].filter(Boolean).join(' · ')
    case 'quality_reviewer': return [result.value?.node_name === 'copy_review' ? '文案复审通过' : '质量审核通过',
      data.score != null ? data.score + ' 分' : null].filter(Boolean).join(' · ')
    default: return ''
  }
})
const taskFinished = computed(() => ['completed', 'failed', 'canceled', 'review_required'].includes(props.detail.task.status))
let copyVersion = 0
function resetPanel() {
  ++copyVersion
  copyState.value = ''
  void nextTick(() => {
    const body = panel.value?.closest('.dialog-body')
    if (body) body.scrollTop = 0
  })
}
watch([() => props.modelValue, () => props.detail.task.execution_id], () => {
  selection.value = ''
  tab.value = 'log'
  resetPanel()
})
watch(index, () => {
  selection.value = ''
  resetPanel()
})
watch([tab, () => active.value?.id], resetPanel)
watch(() => events.value.at(-1)?.id, () => {
  // A new event can change the data behind the copy button without changing tabs.
  ++copyVersion
  copyState.value = ''
})
function selectAttempt(event: Event) {
  const select = event.target as HTMLSelectElement
  selection.value = select.selectedIndex === 0 ? '' : select.value
}
function move(n: number) {
  const adjacent = steps.value[index.value + n]
  if (adjacent) emit('update:selected', adjacent.key)
}
function changeTab(value: Tab, focus = false) {
  tab.value = value
  if (focus) void nextTick(() => tabList.value?.querySelector<HTMLElement>('[aria-selected=true]')?.focus())
}
function keys(event: KeyboardEvent) {
  const i = tabs.findIndex((item) => item.id === tab.value)
  const next: Record<string, number> = {
    ArrowLeft: (i + tabs.length - 1) % tabs.length, ArrowRight: (i + 1) % tabs.length,
    Home: 0, End: tabs.length - 1,
  }
  if (!Object.hasOwn(next, event.key)) return
  event.preventDefault()
  changeTab(tabs[next[event.key]].id, true)
}
async function copy() {
  const version = ++copyVersion
  try {
    const value = showingReport.value
      ? [evidence.value.note, ...evidence.value.sources, '', reportText.value].join('\n')
      : outputText(currentValue.value)
    await navigator.clipboard.writeText(value)
    if (copyVersion === version) copyState.value = '已复制'
  } catch {
    if (copyVersion === version) copyState.value = '请选中文字手动复制'
  }
}
</script>
<template>
  <AppDialog :model-value="modelValue" :title="step.name" drawer @update:model-value="emit('update:modelValue', $event)">
    <template #eyebrow>
      <span class="trace-eyebrow"><AppIcon :name="step.icon" :size="16" />创作流程 · {{ index + 1 }} / {{ steps.length }}</span>
    </template>
    <template #heading-actions>
      <div class="trace-pager">
        <button type="button" class="icon-button" aria-label="上一个节点" :title="steps[index - 1]?.name"
          :disabled="index === 0" @click="move(-1)"><AppIcon name="chevron-left" :size="19" /></button>
        <button type="button" class="icon-button" aria-label="下一个节点" :title="steps[index + 1]?.name"
          :disabled="index === steps.length - 1" @click="move(1)"><AppIcon name="chevron-right" :size="19" /></button>
      </div>
    </template>
    <template #toolbar>
      <div ref="tabList" class="trace-tabs" role="tablist" aria-label="节点详情" @keydown="keys">
        <button v-for="item in tabs" :id="'trace-' + item.id" :key="item.id" role="tab"
          aria-controls="trace-panel" :aria-selected="tab === item.id" :tabindex="tab === item.id ? 0 : -1"
          @click="changeTab(item.id)">{{ item.name }}</button>
      </div>
    </template>

    <section v-if="modelValue" id="trace-panel" ref="panel" class="trace-panel" role="tabpanel"
      :aria-labelledby="'trace-' + tab" tabindex="0">
      <div v-if="error" class="trace-warning" role="alert">
        <span>{{ error }} 正在显示上次获取的记录。</span>
        <button class="text-button" :disabled="refreshing" @click="emit('refresh')">重试</button>
      </div>
      <div v-if="!showingReport || attempts.length > 1" class="trace-meta">
        <div v-if="!showingReport" class="trace-status" aria-live="polite">
          <StatusBadge :status="status" :label="statusText[status] || status" />
          <span v-if="events.length">{{ events.length }} 条事件</span>
        </div>
        <select v-if="attempts.length > 1" class="select" aria-label="选择执行记录" :value="active?.id"
          @change="selectAttempt">
          <option v-for="(item, i) in attempts" :key="item.id" :value="item.id">
            {{ item.name }} · {{ statusText[item.events.at(-1)?.status || ''] || '未知' }}{{ i === 0 ? '（当前）' : '' }}
          </option>
        </select>
        <button v-else class="icon-button" aria-label="刷新节点记录" title="刷新节点记录" :disabled="refreshing"
          @click="emit('refresh')"><AppIcon name="refresh" :size="17" /></button>
      </div>
      <div :key="step.key + '-' + tab + '-' + active?.id" class="trace-content">
        <div v-if="!events.length" class="trace-empty">
          <AppIcon :name="step.icon" :size="28" />
          <h3>{{ status === 'running' ? '正在执行，等待日志写入' : '暂无执行记录' }}</h3>
          <p>{{ step.description }}</p>
          <p>{{ failure || (taskFinished ? '任务已结束，没有该节点的记录。' :
            status === 'running' ? '新事件写入后会自动更新。' : '这一步的输入、输出和日志将在执行后显示。') }}</p>
        </div>
        <template v-else-if="tab === 'log'">
          <div v-if="failure" class="trace-failure">
            <AppIcon name="warning" :size="18" />
            <div>
              <strong>{{ status === 'canceled' ? '任务已取消' : '失败原因' }}</strong>
              <p>{{ failure }}</p>
              <small v-if="payload.error_code">{{ payload.error_code }}</small>
            </div>
          </div>
          <div class="trace-overview">
            <p v-if="provider || remote?.model" class="trace-model">
              <AppIcon name="spark" :size="16" />{{ provider || remote?.model }}
            </p>
            <dl class="trace-stats">
              <div><dt>{{ duration ? '含等待耗时' : '执行耗时' }}</dt><dd>{{ duration || elapsedText(measured?.elapsed_ms) }}</dd></div>
              <div><dt>输入 / 输出 Tokens</dt><dd>{{ measured?.prompt_tokens ?? '未记录' }} / {{ measured?.completion_tokens ?? '未记录' }}</dd></div>
              <div><dt>预估费用</dt><dd>{{ billingUnknown ? '待核对' : measured?.cost == null ? '未记录' : moneyText(measured.cost) + ' USD' }}</dd></div>
            </dl>
          </div>
          <button v-if="summary" class="trace-summary" type="button" @click="changeTab('output', true)">
            <span><strong>输出摘要</strong><span>查看完整输出 <AppIcon name="chevron-right" :size="15" /></span></span>
            <span>{{ summary }}</span>
          </button>
          <div v-if="remote" class="trace-remote">
            <span>远端视频 · 第 {{ remote.round }} 轮</span>
            <strong>{{ remoteStatuses[remote.status] || remote.remote_status || remote.status }}</strong>
            <p v-if="remote.remote_id">厂商任务 ID　{{ remote.remote_id }}</p>
            <p v-if="remote.error_message">{{ remote.error_message }}</p>
          </div>
          <h3 class="timeline-heading">事件时间线</h3>
          <ol class="trace-timeline">
            <li v-for="(event, i) in events" :key="event.id || i" :class="'trace-' + event.status">
              <div class="trace-line">
                <strong>{{ eventLabel(event, i) }}</strong>
                <time :datetime="event.create_time">{{ timestamp(event.create_time, true) }}</time>
              </div>
              <p v-if="event.status === 'running'">{{ i ? '服务继续处理本次请求。' : step.description }}</p>
              <p v-else-if="event.status === 'success'">{{ event.node_name === 'copy_review' ? '本次只复审了文案。' :
                present(event.output_data) ? '已保存节点输出。' : '没有保存输出快照。' }}</p>
              <p v-else-if="fields(event.output_data).error_code">{{ fields(event.output_data).error_code }}</p>
            </li>
          </ol>
        </template>
        <template v-else>
          <div v-if="!showingReport" class="trace-actions">
            <h3>{{ tab === 'raw' ? '原始记录 · JSON' : tab === 'input' ? '节点输入' : '节点输出' }}</h3>
            <button v-if="present(currentValue)" type="button" class="text-button" @click="copy">
              <AppIcon :name="copyState === '已复制' ? 'check' : 'copy'" :size="16" />
              <span aria-live="polite">{{ copyState || '复制' }}</span>
            </button>
          </div>
          <p v-if="!present(currentValue)" class="trace-missing">{{ emptyText }}</p>
          <template v-else-if="tab === 'raw'">
            <p class="trace-caption">按时间排列的事件快照，敏感字段和链接参数已隐藏。</p>
            <pre class="trace-raw">{{ outputText(raw) }}</pre>
          </template>
          <template v-else-if="showingReport">
            <AnalysisReport :source="analysis" :evidence="evidence">
              <template #status>
                <div class="trace-status report-status" aria-live="polite">
                  <StatusBadge :status="status" :label="statusText[status] || status" />
                  <span>{{ events.length }} 条事件</span>
                </div>
              </template>
              <template #actions>
                <button type="button" class="text-button report-copy" @click="copy">
                  <AppIcon :name="copyState === '已复制' ? 'check' : 'copy'" :size="16" />
                  <span aria-live="polite">{{ copyState || '复制报告' }}</span>
                </button>
              </template>
            </AnalysisReport>
            <details v-if="present(reportInfo)" class="report-info">
              <summary>查看分析参数</summary>
              <TraceValue :value="reportInfo" />
            </details>
          </template>
          <template v-else>
            <div v-if="tab === 'output' && media.length" class="trace-media">
              <button v-for="asset in media" :key="asset.id" type="button" class="trace-preview"
                :aria-label="'预览' + assetKind(asset)" @click="emit('preview', asset)">
                <MediaPreview v-if="asset.type === 'image' && archivePath(asset.url)" :src="asset.url"
                  alt="" compact />
                <AppIcon v-else :name="asset.type === 'image' ? 'image' : 'video'" :size="20" />
                <span>{{ assetKind(asset) }}{{ asset.is_mock ? '（示例）' : '' }}</span>
                <AppIcon name="external" :size="14" />
              </button>
            </div>
            <TraceValue :value="currentValue" :linked-evidence="tab === 'input' ? linkedEvidence : undefined" />
          </template>
        </template>
      </div>
    </section>
  </AppDialog>
</template>

<style scoped>
.trace-eyebrow, .trace-pager, .trace-meta, .trace-status, .trace-model, .trace-summary > span:first-child,
.trace-summary > span:first-child span, .trace-actions, .trace-line, .trace-failure, .trace-warning, .trace-remote {
  display: flex;
  align-items: center;
  gap: 8px;
}
.trace-eyebrow { color: var(--primary-hover); font-size: 13px; font-weight: 550; margin-bottom: 4px; }
.trace-pager { margin-left: auto; gap: 4px; padding-right: 12px; border-right: 1px solid var(--border); }
.trace-pager .icon-button { height: 38px; width: 38px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.trace-tabs { display: flex; flex: none; gap: 14px; padding: 0 24px; border-bottom: 1px solid var(--border); }
.trace-tabs button { padding: 0 10px; height: 49px; border-bottom: 3px solid transparent; color: var(--text-muted); font-weight: 500; }
.trace-tabs button:focus-visible, .trace-panel:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }
.trace-tabs button:hover { color: var(--primary-hover); background: var(--surface-blue); }
.trace-tabs button[aria-selected=true] { border-color: var(--primary); color: var(--primary-hover); font-weight: 650; }
.trace-panel { min-width: 0; overflow-wrap: anywhere; }
.trace-meta, .trace-actions, .trace-line, .trace-warning { justify-content: space-between; flex-wrap: wrap; }
.trace-meta { margin-bottom: 16px; min-height: 38px; }
.report-status { margin-right: auto; }
.report-copy { min-height: 38px; padding-inline: 6px; }
.trace-meta .select { width: auto; max-width: 100%; font-size: 13px; }
.trace-status { font-size: 13px; color: var(--text-muted); gap: 12px; }
.trace-content { min-width: 0; }
.trace-panel h3, .trace-summary strong { font-size: 15px; font-weight: 600; color: var(--text-main); }
.trace-overview { border-radius: var(--radius-md); background: var(--surface-blue); padding: 16px 18px; }
.trace-model { color: var(--primary-hover); font-weight: 600; margin-bottom: 14px; }
.trace-stats { display: grid; grid-template-columns: 1fr 1.25fr 1fr; gap: 12px; margin: 0; }
.trace-stats dt { font-size: 12px; color: var(--text-muted); }
.trace-stats dd { margin: 4px 0 0; font-size: 15px; font-weight: 600; font-variant-numeric: tabular-nums; }
.trace-failure, .trace-warning { padding: 13px 15px; border-radius: 10px; background: var(--danger-light); color: var(--danger); margin-bottom: 16px; align-items: flex-start; }
.trace-failure .app-icon { margin-top: 2px; flex-shrink: 0; }
.trace-failure p { margin-top: 3px; white-space: pre-wrap; }
.trace-warning { background: var(--warning-light); color: var(--warning); }
.trace-summary, .trace-remote { margin-top: 16px; width: 100%; border-radius: var(--radius-md); text-align: left; padding: 14px 16px; border: 1px solid var(--border); }
.trace-summary:hover { border-color: var(--focus); }
.trace-summary > span:first-child { justify-content: space-between; gap: 10px; }
.trace-summary > span:first-child span { color: var(--primary-hover); font-size: 13px; gap: 3px; }
.trace-summary > span:last-child { color: var(--text-muted); margin-top: 7px; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }
.trace-remote { flex-wrap: wrap; justify-content: space-between; }
.trace-remote p { width: 100%; font-size: 13px; color: var(--text-muted); }
.timeline-heading { margin: 26px 0 15px; }
.trace-timeline { list-style: none; padding: 0; margin: 0; }
.trace-timeline li { position: relative; padding: 0 0 22px 25px; }
.trace-timeline li::before { content: ''; position: absolute; top: 6px; left: 2px; width: 10px; height: 10px; border-radius: 50%; background: var(--primary); box-shadow: 0 0 0 3px var(--primary-light); }
.trace-timeline li.trace-success::before { background: var(--success); box-shadow: 0 0 0 3px var(--success-light); }
.trace-timeline li.trace-failed::before { background: var(--danger); box-shadow: 0 0 0 3px var(--danger-light); }
.trace-timeline li:not(:last-child)::after { content: ''; position: absolute; top: 21px; bottom: 0; left: 6px; background: var(--border); width: 2px; }
.trace-line { gap: 4px; }
.trace-line time, .trace-timeline p, .trace-caption, .trace-missing { font-size: 13px; color: var(--text-muted); }
.trace-timeline p { margin-top: 4px; }
.trace-line time { font-variant-numeric: tabular-nums; }
.trace-actions { margin-bottom: 16px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
.trace-actions button { min-height: 38px; padding-inline: 6px; }
.report-info { margin-top: 24px; border-top: 1px solid var(--border); }
.report-info summary { cursor: pointer; padding: 14px 0; color: var(--primary-hover); font-weight: 550; }
.trace-media { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 20px; }
.trace-preview {
  display: flex; align-items: center; gap: 10px; flex: 1 1 155px; min-height: 50px;
  padding: 8px 12px; border-radius: 10px; border: 1px solid var(--border);
  font-weight: 550; color: var(--primary-hover);
}
.trace-preview:hover { background: var(--surface-blue); border-color: var(--primary); }
.trace-preview > .app-icon:last-child { margin-left: auto; }
.trace-preview .media-preview { width: 46px; height: 46px; flex-shrink: 0; border-radius: 6px; }
.trace-caption { margin-bottom: 12px; }
.trace-raw { margin: 0; padding: 16px; background: var(--bg-main); border-radius: 10px; font: 13px/1.7 Consolas, monospace; white-space: pre-wrap; word-break: break-word; tab-size: 2; overflow-wrap: anywhere; }
.trace-empty { padding: 55px 12px; color: var(--text-muted); text-align: center; }
.trace-empty > .app-icon { color: var(--primary); }
.trace-empty h3 { margin: 13px 0 6px; }
.trace-empty p { margin: 5px auto; max-width: 370px; }
@media (prefers-reduced-motion: no-preference) {
  .trace-content { animation: show-trace 160ms ease-out; }
  .trace-summary, .trace-tabs button { transition: border-color 160ms, background 160ms; }
}
@keyframes show-trace {
  from { opacity: 0.5; transform: translateY(3px); }
  to { opacity: 1; transform: translateY(0); }
}
@media (max-width: 600px) {
  .trace-tabs { padding: 0 10px; gap: 0; }
  .trace-tabs button { padding-inline: 3px; flex: 1; }
  .trace-pager { padding-right: 6px; gap: 4px; }
  .trace-pager .icon-button, .trace-meta .icon-button { width: 44px; height: 44px; }
  .trace-meta { gap: 10px; }
  .trace-meta .select { width: 100%; min-height: 44px; }
  .trace-overview { padding: 14px; }
  .trace-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .trace-stats dd { font-size: 14px; }
  .trace-stats div:nth-child(2) { grid-column: 1/-1; grid-row: 2; }
  .trace-line { align-items: flex-start; flex-direction: column; }
  .trace-actions button { min-height: 44px; }
  .report-copy { min-height: 44px; padding-inline: 2px; }
  .report-status > span:last-child { display: none; }
  .trace-raw { padding: 12px; white-space: pre-wrap; font-size: 12px; }
}
</style>
