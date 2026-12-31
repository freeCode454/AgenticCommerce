<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import client from '@/api/client'
import { resultTab, revisionLabels, imageTargets } from '@/config/workflow'
import { useUiStore } from '@/stores/ui'
import type { ApiResponse, RevisionTarget, TaskDetail } from '@/types'
import { createSubmissionKey } from '@/utils/submissionKey'
import { errorMessage } from '@/utils/format'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import GenerationModels from '@/components/ui/GenerationModels.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'

const props = defineProps<{ modelValue: boolean; detail: TaskDetail; tab: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
const router = useRouter(), ui = useUiStore(), key = createSubmissionKey()
const groups = [
  { id: 'copy', label: '文案', icon: 'file', hint: '例如，缩短句子，突出使用场景，保留已核实的规格。' },
  { id: 'images', label: '图片', icon: 'image', hint: '例如，改用柔和的自然光，保持商品外观和比例。' },
  { id: 'videos', label: '视频', icon: 'video', hint: '例如，镜头平稳推进，最后停在产品细节上。' },
]
const target = ref<RevisionTarget>('copy'), drafts = ref<Partial<Record<RevisionTarget, string>>>({})
const instruction = computed({
  get: () => drafts.value[target.value] ?? '',
  set: (value: string) => { drafts.value[target.value] = value },
})
const error = ref(''), busy = ref(false)
const version = ref('')
const confirmed = ref(false)
const videoWarning = computed(() => target.value === 'video' && props.detail.revision_options?.confirm_video_resubmission)
const targets = computed(() => props.detail.revision_options?.targets ?? [])
const group = computed(() => resultTab(target.value))
const current = computed(() => groups.find(item => item.id === group.value)!)
const copyTargets = computed(() => targets.value.filter(key => resultTab(key) === 'copy'))
const cost = computed(() => ({ copy: '文案生成 1 次', images: '生成 1 张图', videos: '生成 1 段视频' })[group.value])
const models = computed(() => ({ copy: ['llm'], images: ['image', 'llm'], videos: ['video', 'llm'] })[group.value])
const scope = computed(() => {
  if (group.value === 'videos') return '使用归档主图作为首帧，沿用现有文案和全部图片。'
  if (group.value === 'images') return '沿用文案、另外两张图和原视频。' + (target.value === 'main' ? '更换主图不会更新视频首帧。' : '')
  return target.value === 'copy' ? '沿用全部图片和视频。' : '保留其他文案段落、全部图片和视频。'
})
const oldCopy = computed(() => {
  const field = target.value
  const copy = props.detail.copy
  if (!copy || field === 'copy' || field === 'main' || field === 'detail' || field === 'scene' || field === 'video') return ''
  const value = copy[field]
  return Array.isArray(value) ? value.join(field === 'keywords' ? ' · ' : '\n') : value
})
const available = (id: string) => targets.value.find(key => resultTab(key) === id)
const stale = computed(() => version.value !== props.detail.revision_options?.source_version || !targets.value.includes(target.value))
watch(() => props.modelValue, open => {
  if (!open) return
  version.value = props.detail.revision_options?.source_version ?? ''
  confirmed.value = false
  target.value = available(props.tab) ?? targets.value[0]
  error.value = ''
  drafts.value = {}
})
watch(target, () => { error.value = '' })
async function submit() {
  if (busy.value || stale.value || !version.value || (videoWarning.value && !confirmed.value)) return
  const source = props.detail.task.id
  const payload = {
    target: target.value, instruction: instruction.value.trim(), source_version: version.value,
    ...(videoWarning.value ? { confirm_video_resubmission: confirmed.value } : {}),
  }
  busy.value = true
  error.value = ''
  try {
    const { data } = await client.post<ApiResponse<{ task_id: string }>>(
      '/tasks/' + encodeURIComponent(source) + '/revisions', payload,
      { headers: { 'Idempotency-Key': key.forPayload({ source, ...payload }) } },
    )
    key.reset()
    if (router.currentRoute.value.params.taskId !== source) return
    emit('update:modelValue', false)
    ui.notify('已保存独立任务，原成果仍可查看。')
    await router.push({ path: '/workbench/' + data.data.task_id, query: { tab: resultTab(payload.target) } })
  } catch (cause) {
    error.value = errorMessage(cause, '提交未确认，请使用相同内容重试。')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppDialog :model-value="modelValue" title="局部重做" :busy="busy"
    description="每次选择一项，结果另存为新任务。原任务和审核记录保留。"
    @update:model-value="emit('update:modelValue', $event)">
    <form v-if="modelValue" id="revision-form" @submit.prevent="submit">
      <div class="types" role="group" aria-label="选择重做类型">
        <button v-for="item in groups" :key="item.id" type="button" :aria-pressed="item.id === group"
          :disabled="busy || !available(item.id)" @click="target = available(item.id) ?? target">
          <AppIcon :name="item.icon" :size="17" />{{ item.label }}
        </button>
      </div>
      <p v-if="targets.length === 1" class="limited">当前仅可重做{{ revisionLabels[target] }}。如需改其他部分，请先补全文案并确认素材已归档。</p>
      <div v-if="group === 'copy'" class="field">
        <label for="revision-field">改写范围</label>
        <select id="revision-field" v-model="target" class="select" :disabled="busy">
          <option v-for="item in copyTargets" :key="item" :value="item">{{ revisionLabels[item] }}</option>
        </select>
        <details v-if="oldCopy" class="original">
          <summary>查看原文</summary><p>{{ oldCopy }}</p>
        </details>
      </div>
      <div v-else-if="group === 'images'" class="images" role="group" aria-label="选择一张图片">
        <button v-for="item in imageTargets" :key="item" type="button" :aria-pressed="target === item"
          :disabled="busy || !targets.includes(item)" @click="target = item">
          <MediaPreview :src="detail.assets.find(asset => asset.sub_type === item)?.url" compact alt="" />
          <span>{{ revisionLabels[item] }}<AppIcon v-if="target === item" name="check" :size="15" /></span>
        </button>
      </div>
      <div v-else class="frame">
        <MediaPreview :src="detail.assets.find(asset => asset.sub_type === 'main')?.url" compact alt="视频首帧" />
        <div><strong>商品展示视频</strong><p>沿用原分镜 · 5 秒 · 16:9</p></div>
      </div>
      <div class="field">
        <div class="row between">
          <label for="revision-instruction">调整要求 <span>（选填）</span></label>
          <small>{{ instruction.length }} / 400</small>
        </div>
        <textarea id="revision-instruction" v-model="instruction" class="textarea" rows="3" :disabled="busy"
          :placeholder="current.hint" maxlength="400" />
      </div>
      <div class="impact" role="status">
        <strong>{{ cost }}，再审核 1 次</strong>
        <p>{{ scope }}</p>
        <p>可能产生模型费用，不自动重试。交付前请人工核对画面和文案。</p>
      </div>
      <GenerationModels :kinds="models" />
      <label v-if="videoWarning" class="video-warning">
        <input v-model="confirmed" type="checkbox" required :disabled="busy" />
        <span>上次视频可能仍在执行或已计费。我已核对厂商记录，确认再次提交。</span>
      </label>
      <p v-if="error || stale" class="form-error" role="alert">{{ stale ? '原任务已变化，请关闭后刷新再选择。' : error }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy" @click="emit('update:modelValue', false)">取消</button>
      <button form="revision-form" type="submit" class="btn btn-primary" :disabled="busy || stale || (videoWarning && !confirmed)">
        <span v-if="busy" class="spinner" /><AppIcon v-else name="spark" :size="16" />
        {{ busy ? '正在提交…' : '重做' + revisionLabels[target] }}
      </button>
    </template>
  </AppDialog>
</template>

<style scoped>
.types, .images { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 18px; }
.types { padding: 4px; gap: 3px; background: var(--bg-main); border-radius: 10px; }
.types button, .images button { border-radius: 8px; color: var(--text-muted); font-weight: 550; }
.types button, .images span { display: flex; justify-content: center; align-items: center; gap: 5px; min-height: 40px; }
.types button:hover:enabled, .images button:hover:enabled { color: var(--primary-hover); background: var(--surface-blue); }
.types button[aria-pressed=true] { background: white; color: var(--primary-hover); box-shadow: 0 1px 4px #20385c21; }
.images button { min-width: 0; padding: 4px 4px 0; border: 1px solid var(--control-border); }
.images button[aria-pressed=true] { color: var(--primary-hover); background: var(--surface-blue); border-color: var(--primary); box-shadow: inset 0 0 0 1px var(--primary); }
.images .media-preview { height: clamp(70px, 20vw, 110px); border-radius: 5px; }
.images :deep(img), .frame :deep(img) { object-fit: contain; }
.frame { display: flex; gap: 14px; align-items: center; margin-bottom: 18px; }
.frame .media-preview { width: 72px; height: 72px; border-radius: 8px; }
.frame p, label span, small, .limited, .original { font-size: 13px; color: var(--text-muted); font-weight: 400; }
.limited { margin: -6px 0 12px; }
.original { margin-top: 5px; }
.original summary { color: var(--primary-hover); cursor: pointer; }
.original p { white-space: pre-line; overflow-wrap: anywhere; max-height: 110px; overflow-y: auto; }
.textarea { min-height: 84px; line-height: 1.6; }
.impact { color: #405a7a; padding: 12px 14px; background: var(--surface-blue); border-radius: 8px; font-size: 13px; }
.impact strong { display: block; color: var(--text-main); font-size: 14px; margin-bottom: 4px; }
.video-warning { margin-top: 14px; display: flex; align-items: flex-start; gap: 8px; padding: 12px; border-radius: 8px; color: var(--warning); background: var(--warning-light); }
.video-warning input { flex-shrink: 0; margin: 3px 0 0; width: 16px; height: 16px; }
:deep(.model-details) { margin: 5px 0 -6px; }
@media (max-width: 480px) {
  .images { gap: 5px; }
  .images span { font-size: 12px; gap: 2px; }
  .images span .app-icon { width: 12px; }
}
</style>
