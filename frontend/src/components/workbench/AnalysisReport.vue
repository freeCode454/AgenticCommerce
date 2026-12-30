<script setup lang="ts">
import { computed, h, nextTick, ref, watch, type VNodeChild } from 'vue'
import type { Token, Tokens } from 'marked'
import { analysisText, analysisTokens, bilingualHeading, reportChapters, reportSources } from '@/utils/analysisReport'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{ source: string; evidence?: ReturnType<typeof reportSources> }>()
const blocks = computed(() => analysisTokens(props.source))
const chapters = computed(() => reportChapters(blocks.value))
const article = ref<HTMLElement>()
const contents = ref<HTMLDetailsElement>()
const trigger = ref<HTMLElement>()

function closeContents(restoreFocus = false) {
  if (!contents.value?.open) return
  contents.value.open = false
  if (restoreFocus) trigger.value?.focus({ preventScroll: true })
}

function closeOutside(event: Event) {
  if (!contents.value?.contains(event.target as Node)) closeContents()
}

function onEscape(event: KeyboardEvent) {
  if (!contents.value?.open) return
  event.preventDefault()
  event.stopPropagation()
  closeContents(true)
}

watch(contents, (menu, _, onCleanup) => {
  if (!menu) return
  document.addEventListener('pointerdown', closeOutside)
  document.addEventListener('focusin', closeOutside)
  onCleanup(() => {
    document.removeEventListener('pointerdown', closeOutside)
    document.removeEventListener('focusin', closeOutside)
  })
})

async function jump(index: number) {
  closeContents()
  await nextTick()
  const target = index < 0 ? article.value : article.value?.querySelector<HTMLElement>('[data-chapter="' + index + '"]')
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'start', inline: 'nearest' })
}

function heading(token: Tokens.Heading, index: number) {
  const text = analysisText(token.tokens).trim()
  const level = Math.min(6, 2 + token.depth)
  const parts = bilingualHeading(text)
  const attrs = index < 0 ? {} : { 'data-chapter': index, tabindex: -1 }
  return h('h' + level, attrs, !parts || token.depth === 1 ? text :
    [parts[1], ' ', h('small', '(' + parts[2] + ')')])
}

// Only create known Vue elements. Links, embedded media and HTML from the model
// never become active URLs, attributes or DOM elements.
function render(tokens: Token[], depth = 0): VNodeChild[] {
  if (depth > 20) return tokens.map(token => token.raw)
  return tokens.map((token, index): VNodeChild => {
    const inner = 'tokens' in token ? token.tokens : undefined
    const children = () => render(inner ?? [], depth + 1)
    switch (token.type) {
      case 'space': case 'def': return null
      case 'heading': return heading(token as Tokens.Heading, depth === 0 ? index : -1)
      case 'paragraph': return h('p', children())
      case 'list': return h(token.ordered ? 'ol' : 'ul',
        token.ordered ? { start: token.start } : {},
        token.items.map((item: Tokens.ListItem) => h('li', render(item.tokens, depth + 1))))
      case 'strong': case 'em': case 'del': case 'blockquote': return h(token.type, children())
      case 'hr': case 'br': return h(token.type)
      case 'codespan': return h('code', token.text)
      case 'code': return h('pre', [h('code', token.text)])
      case 'checkbox': return token.checked ? '☑ ' : '☐ '
      case 'table': {
        const row = (cells: Tokens.TableCell[]) => h('tr', cells.map(cell =>
          h(cell.header ? 'th' : 'td', render(cell.tokens, depth + 1))))
        return h('div', { class: 'report-table', tabindex: 0 }, [
          h('table', [h('thead', [row(token.header)]), h('tbody', token.rows.map(row))]),
        ])
      }
      default: return inner ? children() : 'text' in token ? token.text : token.raw
    }
  })
}
const ReportBody = () => render(blocks.value)
</script>

<template>
  <article ref="article" class="analysis-report" tabindex="-1" aria-label="需求分析报告">
    <div v-if="chapters.length > 1 || $slots.actions" class="report-tools" :class="{ 'has-actions': $slots.actions }">
      <slot name="status" />
      <details v-if="chapters.length > 1" ref="contents" class="report-contents" @keydown.esc="onEscape">
        <summary ref="trigger"><AppIcon name="list" :size="17" />章节目录<AppIcon name="chevron-down" :size="14" /></summary>
        <nav aria-label="报告章节">
          <button type="button" @click="jump(-1)">回到报告开头</button>
          <button v-for="chapter in chapters" :key="chapter.index" type="button" :title="chapter.title"
            :class="{ subsection: chapter.depth > chapters[0].depth }" @click="jump(chapter.index)">
            {{ chapter.label }}
          </button>
        </nav>
      </details>
      <slot name="actions" />
    </div>
    <details v-if="evidence?.sources.length" class="report-evidence">
      <summary>{{ evidence.note }}<span>查看来源</span></summary>
      <ul><li v-for="(sourceName, i) in evidence.sources" :key="i">{{ sourceName }}</li></ul>
    </details>
    <p v-else-if="evidence" class="report-evidence"><AppIcon name="info" :size="16" />{{ evidence.note }}</p>
    <div class="report-body"><ReportBody /></div>
  </article>
</template>

<style scoped>
.analysis-report {
  min-width: 0;
  overflow-wrap: anywhere;
  line-height: 1.85;
  color: #34435d;
  font-size: 14px;
}
.report-tools {
  display: flex; align-items: center; gap: 16px; flex-wrap: wrap;
  position: sticky; top: -22px; z-index: 2; background: var(--bg-card);
  padding-block: 6px; margin: 0 0 14px; border-bottom: 1px solid var(--border);
}
.report-contents { min-width: 0; line-height: 1.5; font-size: 13px; }
.report-contents summary {
  display: flex; align-items: center; gap: 6px; cursor: pointer;
  padding-inline: 10px; min-height: 36px; color: var(--primary-hover);
  border-radius: var(--radius-sm); background: var(--surface-blue); font-weight: 550;
}
.report-contents summary::-webkit-details-marker { display: none; }
.report-contents[open] summary, .report-contents summary:hover { background: var(--primary-light); }
.report-contents[open] summary > :last-child { transform: rotate(180deg); }
.report-contents nav {
  position: absolute; top: 100%; left: 0; width: min(100%, 420px); max-height: min(46dvh, 400px);
  overflow: auto; overscroll-behavior: contain; background: var(--bg-card);
  border-radius: var(--radius-md); border: 1px solid var(--border);
  padding: 6px; box-shadow: 0 8px 30px #18396421;
}
.report-contents button {
  display: block; min-height: 40px; width: 100%; padding: 9px 10px; text-align: left;
  border-radius: 6px; font-size: 14px; color: var(--text-main); overflow-wrap: anywhere;
}
.report-contents button:first-child { color: var(--primary-hover); font-weight: 550; }
.has-actions .report-contents nav { left: auto; right: 0; }
.report-contents button.subsection { padding-left: 26px; font-size: 13px; color: var(--text-muted); }
.report-contents button:hover, .report-contents button:focus-visible { background: var(--surface-blue); }
.report-contents button:focus-visible { outline-offset: -2px; }
.report-evidence {
  color: var(--text-muted); background: var(--bg-main); font-size: 13px;
  padding: 9px 12px; line-height: 1.65; border-radius: var(--radius-sm); margin-bottom: 16px;
}
p.report-evidence { display: flex; gap: 8px; }
.report-evidence .app-icon { margin-top: 3px; flex-shrink: 0; }
details.report-evidence { padding-block: 0; }
.report-evidence summary { cursor: pointer; padding-block: 11px; }
.report-evidence summary span { color: var(--primary-hover); margin-left: 6px; }
.report-evidence ul { padding: 0 0 10px 18px; margin: 0; }
.report-body :deep([data-chapter]) { scroll-margin-top: 48px; }
.report-body :deep([data-chapter]:focus-visible) { outline: 2px solid var(--focus); outline-offset: 3px; }
.analysis-report :deep(:is(h3, h4, h5, h6)) {
  font-weight: 650;
  color: var(--text-main);
  line-height: 1.55;
  margin: 22px 0 10px;
  text-wrap: pretty;
}
.analysis-report :deep(h3) { font-size: 19px; margin-bottom: 12px; text-wrap: balance; }
.analysis-report :deep(h4) {
  font-size: 16px;
  color: var(--primary-hover);
  border-top: 1px solid var(--border);
  padding-top: 18px;
}
.analysis-report :deep(:is(h5, h6)) { font-size: 15px; margin-top: 18px; }
.analysis-report :deep(small) { font-size: 13px; font-weight: 450; color: var(--text-muted); }
.report-body :deep(p) { margin: 0 0 12px; }
.analysis-report :deep(strong) { font-weight: 650; color: var(--text-main); }
.report-body :deep(:is(ol, ul)) { margin: 10px 0 14px; padding-left: 1.4em; }
.analysis-report :deep(ol) { padding-left: 1.7em; }
.analysis-report :deep(li) { padding-left: 0.2em; text-wrap: pretty; }
.analysis-report :deep(li + li) { margin-top: 10px; }
.analysis-report :deep(li::marker) { color: var(--primary-hover); font-weight: 600; }
.analysis-report :deep(li > :is(ul, ol)) { margin: 6px 0 0; }
.analysis-report :deep(li li + li) { margin-top: 6px; }
.analysis-report :deep(li li::marker) { color: #6583af; }
.analysis-report :deep(li p) { margin-bottom: 4px; }
.analysis-report :deep(hr) { border: 0; border-top: 1px solid var(--border); margin: 20px 0; }
.analysis-report :deep(hr + h4), .report-body :deep(> :first-child) {
  margin-top: 0; border-top: 0; padding-top: 0;
}
.report-body :deep(> :last-child) { margin-bottom: 0; }
.analysis-report :deep(blockquote), .analysis-report :deep(pre) {
  margin: 12px 0; padding: 12px 14px; border-radius: 8px; background: var(--surface-blue);
}
.analysis-report :deep(blockquote > :last-child) { margin-bottom: 0; }
.analysis-report :deep(pre) { white-space: pre-wrap; }
.analysis-report :deep(code) { font-size: 13px; background: var(--surface-blue); padding: 1px 3px; }
.analysis-report :deep(.report-table) { overflow-x: auto; margin: 12px 0; }
.analysis-report :deep(table) { border-collapse: collapse; width: 100%; font-size: 14px; }
.analysis-report :deep(:is(th, td)) {
  padding: 8px 10px; border: 1px solid var(--border); text-align: left;
  min-width: 7em; vertical-align: top; white-space: normal;
}
.analysis-report :deep(th) { color: var(--text-main); background: var(--surface-blue); }
/* The drawer scrollport starts above its content padding. */
@media (max-width: 767px) {
  .report-tools { top: -16px; }
}
@media (max-height: 520px) {
  .report-tools { top: 0; }
}
@media (max-width: 550px) {
  .report-tools { gap: 8px; }
  .report-contents summary, .report-contents button { min-height: 44px; }
  .report-contents summary { padding-inline: 7px; }
  .analysis-report :deep(h3) { font-size: 18px; }
  .analysis-report :deep(small) { display: block; margin-top: 2px; }
  .analysis-report :deep(ul) { padding-left: 1.2em; }
  .analysis-report :deep(li) { padding-left: 0; }
}
</style>
