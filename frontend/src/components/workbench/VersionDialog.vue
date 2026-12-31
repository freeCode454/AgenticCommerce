<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import client from '@/api/client'
import { revisionLabels } from '@/config/workflow'
import { useUiStore } from '@/stores/ui'
import type { ApiResponse, Asset, Task } from '@/types'
import { createSubmissionKey } from '@/utils/submissionKey'
import { errorMessage, platformText } from '@/utils/format'
import {
  copyFields, copyRow, mediaFields, mediaOf, mediaDifference, versionName, versionLabel, versionStatus,
  type VersionList, type VersionItem, type ContentVersion,
} from '@/utils/contentVersions'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AssetPreviewDialog from '@/components/ui/AssetPreviewDialog.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import PageState from '@/components/ui/PageState.vue'

const props = defineProps<{ task: Task; canManage: boolean }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const ui = useUiStore(), router = useRouter(), restoreKey = createSubmissionKey()
const base = '/skus/' + encodeURIComponent(props.task.sku_id) + '/versions'
const catalog = ref<VersionList>(), compared = ref<ContentVersion[]>([])
const candidateId = ref(''), referenceId = ref('')
const loading = ref(true), paging = ref(false), busy = ref(false)
const error = ref(''), actionError = ref(''), preview = ref<Asset>()
const group = ref<'copy' | 'media'>('copy'), onlyChanged = ref(false)
const candidate = computed(() => compared.value.at(-1))
const chosen = computed(() => !!candidate.value && picked(candidate.value))
const options = computed(() => {
  const combined = [...(catalog.value?.items || []), ...(catalog.value?.pinned || [])]
  return [...new Map(combined.map(item => [item.id, item])).values()]
})
const rows = computed(() => copyFields.map(key => copyRow(compared.value, key)))
const changes = computed(() => rows.value.filter(row => row.changed).length)
const picked = (item: VersionItem) => !item.reason && item.task_id === (
  catalog.value?.selected_tasks ? catalog.value.selected_tasks[item.platform || 'amazon'] : catalog.value?.selected_task_id
)
const name = (item: VersionItem) => (picked(item) ? '已采用 · ' : '') + versionLabel(item)
let listController: AbortController | undefined, contentController: AbortController | undefined
let disposed = false
onBeforeUnmount(() => {
  disposed = true
  listController?.abort()
  contentController?.abort()
})

async function fetchList(more = false) {
  if (busy.value || paging.value) return
  listController?.abort()
  const controller = listController = new AbortController()
  if (more) paging.value = true
  else {
    loading.value = true
    contentController?.abort()
    compared.value = []
    error.value = ''
  }
  actionError.value = ''
  try {
    const { data } = await client.get<ApiResponse<VersionList>>(base, {
      params: { task_id: props.task.id, page: more ? (catalog.value?.page || 1) + 1 : 1, page_size: 12 },
      signal: controller.signal,
    })
    if (controller.signal.aborted) return
    const list = data.data
    if (more && catalog.value) {
      if (catalog.value.selection_version !== list.selection_version || catalog.value.total !== list.total)
        throw new Error('changed')
      list.items = [...catalog.value.items, ...list.items]
    }
    catalog.value = list
    if (!more && options.value.length) {
      const ids = options.value.map(item => item.id)
      const current = 't_' + props.task.id
      const source = list.source_version_id || props.task.config?.restored_from?.version_id || 't_' + props.task.config?.revision?.source_task_id
      candidateId.value = ids.includes(current) ? current : ids[0]
      const sameChannel = options.value.filter(item => (item.platform || 'amazon') === (props.task.config?.platform || 'amazon')).map(item => item.id)
      referenceId.value = [source, 't_' + list.selected_task_id, ...sameChannel, ...ids]
        .find(id => ids.includes(id) && id !== candidateId.value) || ''
      await compare()
    }
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause, '版本列表已变化或暂不可用，请重新加载。')
  } finally {
    if (!controller.signal.aborted) loading.value = paging.value = false
  }
}

async function compare() {
  contentController?.abort()
  const controller = contentController = new AbortController()
  const ids = [referenceId.value, candidateId.value].filter(Boolean)
  compared.value = []
  loading.value = true
  actionError.value = error.value = ''
  onlyChanged.value = false
  try {
    const results = await Promise.all(ids.map(async id => {
      const { data } = await client.get<ApiResponse<ContentVersion>>(base + '/' + encodeURIComponent(id), { signal: controller.signal })
      return data.data
    }))
    if (!controller.signal.aborted) compared.value = results
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause, '无法读取版本，请重新加载。')
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

function swap() {
  const original = candidateId.value
  candidateId.value = referenceId.value
  referenceId.value = original
  compared.value = [...compared.value].reverse()
  actionError.value = ''
}

function viewTask(item: VersionItem) {
  emit('close')
  if (item.task_id !== props.task.id) void router.push('/workbench/' + item.task_id)
}

async function act(action: 'restore' | 'select' | 'clear') {
  const item = candidate.value, list = catalog.value
  if (!item || !list || busy.value || loading.value || paging.value || error.value || !props.canManage) return
  const messages = {
    restore: ['恢复为独立副本', '将复制文案和四份归档素材，保留原任务与团队当前版本。恢复免费，交付前需要重新审核。', '确认恢复'],
    select: ['设为团队当前版本', '只更新该平台的团队版本。已采用的文案和素材受保护，其他平台不受影响。', '确认采用'],
    clear: ['取消采用', '移除团队当前版本标记，保留全部内容与审核记录。', '确认取消采用'],
  }
  const [title, message, label] = messages[action]
  if (!await ui.confirm(title, versionLabel(item) + '。' + message, label) || disposed) return
  busy.value = true
  actionError.value = ''
  try {
    const url = base + '/' + encodeURIComponent(item.id)
    const body = { fingerprint: item.fingerprint }
    if (action === 'restore') {
      const { data } = await client.post<ApiResponse<{ task_id: string }>>(url + '/restore', body, {
        headers: { 'Idempotency-Key': restoreKey.forPayload({ url, ...body }) },
      })
      if (disposed) return
      emit('close')
      ui.notify('已恢复为待审核副本，未调用模型。')
      await router.push({ path: '/workbench/' + data.data.task_id, query: { tab: 'review' } })
    } else {
      await client.put(url + '/selection', { ...body, selected: action === 'select', selection_version: list.selection_version })
      if (disposed) return
      emit('changed')
      emit('close')
      ui.notify(action === 'select' ? '已设为团队当前版本。' : '已取消采用。')
    }
  } catch (cause) {
    actionError.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
onMounted(() => void fetchList())
</script>

<template>
  <AppDialog :model-value="true" title="版本对比" wide :busy="busy" @update:model-value="emit('close')">
    <template #eyebrow>
      <span class="sku">{{ task.sku_code || '商品内容' }} · {{ task.sku_name }}</span>
    </template>
    <template #toolbar>
      <div v-if="options.length && !error" class="comparison-controls">
        <div class="pickers" :class="{ solo: !referenceId }">
          <label v-if="referenceId">对照版本
            <select v-model="referenceId" aria-label="对照版本" class="select" :disabled="busy || paging" @change="compare">
              <option v-for="item in options" :key="item.id" :value="item.id" :disabled="item.id === candidateId">{{ name(item) }}</option>
            </select>
          </label>
          <button v-if="referenceId" class="icon-button" aria-label="交换两个版本" title="交换两个版本"
            :disabled="busy || loading || paging" @click="swap"><AppIcon name="swap" :size="19" /></button>
          <label class="candidate">选中版本
            <select v-model="candidateId" aria-label="选中版本" class="select" :disabled="busy || paging" @change="compare">
              <option v-for="item in options" :key="item.id" :value="item.id" :disabled="item.id === referenceId">{{ name(item) }}</option>
            </select>
          </label>
        </div>
        <div class="switcher">
          <div role="group" aria-label="对比内容">
            <button :aria-pressed="group === 'copy'" @click="group = 'copy'">文案</button>
            <button :aria-pressed="group === 'media'" @click="group = 'media'">图片与视频</button>
          </div>
          <button v-if="catalog && catalog.items.length < catalog.total" class="text-button" :disabled="paging || loading || busy"
            @click="fetchList(true)">{{ paging ? '加载中…' : '加载更早版本' }}</button>
          <span v-else class="subtle">共 {{ catalog?.total }} 个版本</span>
        </div>
      </div>
    </template>

    <PageState :loading="loading" :error="error" :empty="!candidate" title="还没有可对比的版本"
      description="任务结束并保存文案后，版本会显示在这里。" @retry="fetchList()">
      <div class="comparison" :class="{ solo: !referenceId }">
        <div v-if="!referenceId" class="single-note">目前只有一个版本。编辑文案或局部重做后，可在这里对比变化。</div>
        <div class="pair headings">
          <div v-for="(item, i) in compared" :key="item.id" :class="{ active: candidate === item }">
            <div class="row wrap">
              <strong>{{ candidate === item ? '选中' : '对照' }} · {{ platformText(item.platform || 'amazon') }}</strong>
              <span v-if="picked(item)" class="tag">团队当前版本</span>
            </div>
            <div class="row wrap meta">
              <span>{{ versionName(item) }} · {{ versionStatus(item) }}</span>
              <span v-if="item.review && ['passed','rejected'].includes(item.review.status)">评分 {{ item.review.score }}</span>
              <button v-if="!item.reason && item.task_id !== task.id" class="text-button"
                :aria-label="'打开' + (i ? '选中' : '对照') + '版本任务'" @click="viewTask(item)">打开任务</button>
            </div>
          </div>
        </div>
        <template v-if="group === 'copy'">
          <div v-if="referenceId" class="summary">
            <span aria-live="polite">{{ changes ? changes + ' 项文案有变化' : '两版文案相同' }}</span>
            <label v-if="changes"><input v-model="onlyChanged" type="checkbox" />只看变化</label>
          </div>
          <section v-for="row in rows.filter(r => !onlyChanged || r.changed)" :key="row.key" class="comparison-row">
            <h3>{{ revisionLabels[row.key] }}<span v-if="row.changed">有变化</span></h3>
            <div class="pair">
              <div v-for="(column, i) in row.columns" :key="compared[i].id" class="copy-cell">
                <b class="mobile-label">{{ candidate === compared[i] ? '选中' : '对照' }}</b>
                <p v-for="(line, j) in column" :key="j">
                  <span v-if="row.key === 'bullets'" class="order">{{ j + 1 }}. </span>
                  <template v-for="(part, k) in line" :key="k"><mark v-if="part.changed">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template>
                </p>
                <span v-if="!column.length || !column[0]?.length" class="subtle">暂无内容</span>
              </div>
            </div>
          </section>
        </template>
        <template v-else>
          <section v-for="field in mediaFields" :key="field" class="comparison-row">
            <h3>{{ revisionLabels[field] }}<span v-if="referenceId">{{ mediaDifference(compared, field) }}</span></h3>
            <div class="pair">
              <div v-for="item in compared" :key="item.id">
                <b class="mobile-label">{{ candidate === item ? '选中' : '对照' }}</b>
                <template v-if="mediaOf(item, field)?.url">
                  <MediaPreview :src="mediaOf(item, field)?.url" :type="field === 'video' ? 'video' : 'image'" controls
                    :alt="(candidate === item ? '选中' : '对照') + revisionLabels[field]" />
                  <button v-if="field !== 'video'" class="text-button expand" @click="preview = mediaOf(item, field)">
                    <AppIcon name="external" :size="14" />放大查看
                  </button>
                </template>
                <p v-else class="unavailable">{{ mediaOf(item, field) ? '暂时没有可用的归档文件' : '此版本缺少该素材' }}</p>
              </div>
            </div>
          </section>
        </template>
      </div>
    </PageState>
    <template v-if="candidate && !error" #footer>
      <div v-if="actionError" class="action-error" role="alert">
        {{ actionError }} <button class="text-button" @click="fetchList()">重新加载</button>
      </div>
      <div v-else class="action-hint">
        <span v-if="!canManage">仅商品负责人和企业管理员可以恢复或采用版本。</span>
        <span v-else-if="candidate.blocked">{{ candidate.blocked }}</span>
        <span v-else-if="chosen">团队当前版本受保护，恢复副本后可编辑。</span>
        <span v-else-if="candidate.reason">恢复后生成待审核副本，保留原记录。</span>
        <span v-else-if="!candidate.can_select">人工审核通过后可设为团队当前版本。</span>
        <span v-else>采用后，团队可从商品页直接打开。</span>
      </div>
      <template v-if="canManage">
        <button v-if="!candidate.blocked" class="btn btn-secondary" :disabled="paging || busy" @click="act('restore')">
          <AppIcon name="copy" :size="16" />恢复为副本
        </button>
        <button v-if="chosen" class="btn btn-secondary" :disabled="paging || busy" @click="act('clear')">取消采用</button>
        <button v-else-if="candidate.can_select" class="btn btn-primary" :disabled="paging || busy" @click="act('select')">采用选中版本</button>
      </template>
    </template>
  </AppDialog>
  <AssetPreviewDialog v-if="preview" :selected="{ ...preview, sku_name: task.sku_name }" @close="preview = undefined" />
</template>

<style scoped>
.sku { display: block; color: var(--text-muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: min(610px, 62vw); }
.comparison-controls { padding: 14px 25px 0; flex-shrink: 0; border-bottom: 1px solid var(--border); }
.pickers, .pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 18px; }
.pickers { grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: end; gap: 9px; }
.solo .pair, .pickers.solo { grid-template-columns: minmax(0, 1fr); }
.pickers label { display: grid; gap: 5px; min-width: 0; color: var(--text-muted); font-size: 13px; font-weight: 550; }
.pickers .select { font-size: 13px; width: 100%; text-overflow: ellipsis; }
.pickers .candidate { color: var(--primary-hover); }
.candidate .select { background-color: var(--surface-blue); border-color: #aac8fb; }
.switcher, .summary { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.switcher { padding-top: 6px; }
.switcher button { min-height: 42px; padding: 0 10px; color: var(--text-muted); font-weight: 550; border-bottom: 2px solid transparent; }
.switcher button[aria-pressed=true] { color: var(--primary-hover); border-color: var(--primary); }
.switcher .text-button { font-size: 13px; color: var(--primary-hover); padding: 0; }
.pair > div { min-width: 0; overflow-wrap: anywhere; }
.headings > div { border: 1px solid var(--border); border-radius: 9px; padding: 10px 13px; }
.headings .active { background: var(--surface-blue); border-color: #c6dafa; }
.meta { font-size: 12px; color: var(--text-muted); margin-top: 3px; gap: 8px; }
.meta .text-button { font-size: 12px; min-height: 24px; }
.summary { color: var(--text-muted); margin: 12px 0 0; }
.summary label { display: flex; align-items: center; min-height: 32px; gap: 7px; cursor: pointer; }
.summary input { width: 16px; height: 16px; accent-color: var(--primary); }
.comparison-row { margin-top: 16px; }
.comparison-row h3 { font-size: 14px; display: flex; align-items: center; gap: 8px; margin: 0 0 9px; }
.comparison-row h3 span { font-size: 12px; font-weight: 500; color: var(--primary-hover); }
.copy-cell, .single-note { background: var(--bg-main); border-radius: 8px; padding: 11px 13px; }
.single-note { color: var(--text-muted); font-size: 13px; margin-bottom: 14px; }
.copy-cell p { line-height: 1.7; white-space: pre-wrap; }
.copy-cell p + p { margin-top: 9px; }
.order { font-weight: 550; color: var(--text-muted); }
mark { background: #ffe9b7; color: #57390a; border-radius: 3px; }
.copy-cell:last-child mark { background: #d5e6ff; color: #103d87; }
.media-preview, .unavailable { border-radius: 9px; height: clamp(160px, 25vh, 245px); }
.media-preview :deep(img) { object-fit: contain; }
.unavailable { display: grid; place-items: center; background: var(--bg-main); color: var(--text-muted); font-size: 13px; }
.expand { font-size: 13px; margin-top: 5px; }
.mobile-label { display: none; }
.action-error, .action-hint { margin-right: auto; min-width: 0; flex: 1; font-size: 13px; color: var(--text-muted); overflow-wrap: anywhere; }
.action-error { color: var(--danger); }
@media (max-width: 680px) {
  .comparison-controls { padding: 10px 16px 0; }
  .pickers { grid-template-columns: minmax(0, 1fr) auto; gap: 6px; }
  .pickers .icon-button { grid-column: 2; grid-row: 1 / 3; align-self: center; }
  .pickers label { display: flex; align-items: center; gap: 5px; white-space: nowrap; font-size: 12px; }
  .pickers .select { font-size: 12px; padding-inline: 6px; min-width: 0; }
  .switcher button { font-size: 13px; padding: 0 6px; }
  .headings { gap: 6px; }
  .headings > div { padding: 8px; font-size: 13px; }
  .pair:not(.headings) { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .comparison:not(.solo) .mobile-label { display: block; color: var(--text-muted); font-size: 12px; margin-bottom: 4px; }
  .comparison-row { margin-top: 13px; }
  .unavailable { height: auto; min-height: 56px; padding: 10px; }
  .action-hint, .action-error { flex-basis: 100%; }
  .btn { font-size: 13px; padding-inline: 10px; }
}
</style>
