<script setup lang="ts">
import { computed } from 'vue'
import { displayValue, fieldName, fields, isObject, present } from '@/utils/nodeTrace'
import AnalysisReport from './AnalysisReport.vue'
import type { reportSources } from '@/utils/analysisReport'

const props = withDefaults(defineProps<{
  value: unknown
  field?: string
  depth?: number
  linkedEvidence?: (text: string) => ReturnType<typeof reportSources>
}>(), {
  field: '', depth: 0,
})
const entries = computed(() => Object.entries(fields(props.value)))
function label(item: unknown, index: number) {
  if (isObject(item) && props.field === 'messages') return displayValue(item.role, 'role')
  if (isObject(item) && props.field === 'assets') return displayValue(item.sub_type, 'sub_type')
  if (isObject(item) && props.field === 'knowledge' && typeof item.name === 'string') return item.name
  return '第 ' + (index + 1) + ' 项'
}
function groupContent(item: unknown) {
  if (isObject(item) && props.field === 'messages' && 'content' in item) return item.content
  return item
}
function compact(value: unknown) {
  return (!isObject(value) && !Array.isArray(value) && String(value).length < 55) || !present(value)
}
function fieldLabel(key: string) {
  if (props.field === 'specs') return key
  if (props.field === 'knowledge') {
    if (key === 'name') return '文档名称'
    if (key === 'content') return '片段内容'
  }
  return fieldName(key)
}
</script>

<template>
  <span v-if="!present(value)" class="trace-muted">{{ Array.isArray(value) ? '无' : '未记录' }}</span>
  <pre v-else-if="depth > 6" class="trace-text">{{ JSON.stringify(value, null, 2) }}</pre>
  <template v-else-if="Array.isArray(value)">
    <div v-if="['keywords', 'sub_types', 'target_agents'].includes(field) && value.every(v => typeof v === 'string')"
      class="trace-tags">
      <span v-for="(item, index) in value" :key="index">{{ displayValue(item, field) }}</span>
    </div>
    <div v-else-if="value.some(v => isObject(v) || Array.isArray(v))" class="trace-groups">
      <details v-for="(item, index) in value" :key="index" :open="field === 'messages' ? fields(item).role === 'user' : index === 0">
        <summary>{{ label(item, index) }}</summary>
        <TraceValue :value="groupContent(item)" :field="field === 'knowledge' ? 'knowledge' : ''"
          :depth="depth + 1" :linked-evidence="linkedEvidence" />
      </details>
    </div>
    <ol v-else class="trace-list">
      <li v-for="(item, index) in value" :key="index">{{ displayValue(item, field) }}</li>
    </ol>
  </template>
  <div v-else-if="isObject(value)" class="trace-fields" :class="{ nested: depth }">
    <template v-for="[key, item] in entries" :key="key">
      <details v-if="['analysis_text', 'requirement_analysis'].includes(key) && typeof item === 'string' && item.trim()">
        <summary>{{ fieldName(key) }}</summary>
        <AnalysisReport :source="item" :evidence="linkedEvidence?.(item)" />
      </details>
      <details v-else-if="['output_schema', 'raw_content', 'prompt_plan'].includes(key)">
        <summary>{{ fieldName(key) }}</summary>
        <pre class="trace-text">{{ typeof item === 'string' ? item : JSON.stringify(item, null, 2) }}</pre>
      </details>
      <div v-else class="trace-pair" :class="{ compact: compact(item) }">
        <div class="trace-label">{{ fieldLabel(key) }}</div>
        <TraceValue :value="item" :field="key" :depth="depth + 1" :linked-evidence="linkedEvidence" />
      </div>
    </template>
  </div>
  <div v-else class="trace-text">{{ displayValue(value, field) }}</div>
</template>

<style scoped>
.trace-fields, .trace-groups, .trace-pair, .trace-tags, .trace-text, details {
  min-width: 0;
  overflow-wrap: anywhere;
}
.trace-fields, .trace-groups { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); }
.trace-pair { display: grid; gap: 7px; grid-template-columns: minmax(0, 1fr); }
.trace-pair.compact { grid-template-columns: minmax(84px, 25%) minmax(0, 1fr); gap: 12px; }
.trace-label { font-weight: 600; color: var(--text-main); }
.compact > .trace-label, .trace-muted { color: var(--text-muted); font-weight: 400; }
.trace-text, .trace-list { white-space: pre-wrap; font: inherit; line-height: 1.75; margin: 0; }
.trace-list { padding-left: 22px; overflow-wrap: anywhere; }
.trace-list li + li { margin-top: 9px; }
.trace-list li::marker { color: var(--primary-hover); font-weight: 600; }
.trace-tags { display: flex; flex-wrap: wrap; gap: 7px; }
.trace-tags span { background: var(--surface-blue); color: var(--primary-hover); padding: 4px 10px; border-radius: 6px; font-size: 13px; max-width: 100%; }
.trace-fields.nested { border-left: 2px solid var(--border); padding-left: 14px; gap: 10px; }
details { border: 1px solid var(--border); padding: 0 14px; border-radius: 10px; }
details[open] { padding-bottom: 14px; }
summary { cursor: pointer; font-weight: 600; min-height: 44px; padding: 11px 0; }
summary::marker { color: var(--text-light); }
summary:hover { color: var(--primary-hover); }
@media (max-width: 550px) {
  .trace-fields.nested { padding-left: 10px; }
  .trace-pair.compact { grid-template-columns: minmax(74px, 32%) minmax(0, 1fr); gap: 8px; }
  .nested .nested .compact { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  details { padding-inline: 10px; }
}
</style>
