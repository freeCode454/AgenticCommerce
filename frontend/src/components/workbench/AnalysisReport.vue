<script setup lang="ts">
import { computed, h, type VNodeChild } from 'vue'
import type { Token, Tokens } from 'marked'
import { analysisText, analysisTokens } from '@/utils/analysisReport'

const props = defineProps<{ source: string }>()
const blocks = computed(() => analysisTokens(props.source))

function heading(token: Tokens.Heading) {
  const text = analysisText(token.tokens).trim()
  const level = Math.min(6, 2 + token.depth)
  const parts = /^(.+[\u4e00-\u9fff].*?)\s*[(（]([A-Za-z][^()（）]*)[)）]$/.exec(text)
  if (!parts || token.depth === 1) return h('h' + level, text)
  return h('h' + level, [parts[1], ' ', h('small', '(' + parts[2] + ')')])
}

// Only create known Vue elements. Links, embedded media and HTML from the model
// never become active URLs, attributes or DOM elements.
function render(tokens: Token[], depth = 0): VNodeChild[] {
  if (depth > 20) return tokens.map(token => token.raw)
  return tokens.map((token): VNodeChild => {
    const inner = 'tokens' in token ? token.tokens : undefined
    const children = () => render(inner ?? [], depth + 1)
    switch (token.type) {
      case 'space': case 'def': return null
      case 'heading': return heading(token as Tokens.Heading)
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
  <article class="analysis-report"><ReportBody /></article>
</template>

<style scoped>
.analysis-report {
  min-width: 0;
  overflow-wrap: anywhere;
  line-height: 1.85;
  color: #34435d;
  font-size: 14px;
}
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
.analysis-report :deep(p) { margin: 0 0 12px; }
.analysis-report :deep(strong) { font-weight: 650; color: var(--text-main); }
.analysis-report :deep(:is(ol, ul)) { margin: 10px 0 14px; padding-left: 1.4em; }
.analysis-report :deep(ol) { padding-left: 1.7em; }
.analysis-report :deep(li) { padding-left: 0.2em; text-wrap: pretty; }
.analysis-report :deep(li + li) { margin-top: 10px; }
.analysis-report :deep(li::marker) { color: var(--primary-hover); font-weight: 600; }
.analysis-report :deep(li > :is(ul, ol)) { margin: 6px 0 0; }
.analysis-report :deep(li li + li) { margin-top: 6px; }
.analysis-report :deep(li li::marker) { color: #6583af; }
.analysis-report :deep(li p) { margin-bottom: 4px; }
.analysis-report :deep(hr) { border: 0; border-top: 1px solid var(--border); margin: 20px 0; }
.analysis-report :deep(hr + h4), .analysis-report :deep(> :first-child) {
  margin-top: 0; border-top: 0; padding-top: 0;
}
.analysis-report :deep(> :last-child) { margin-bottom: 0; }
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
@media (max-width: 550px) {
  .analysis-report :deep(h3) { font-size: 18px; }
  .analysis-report :deep(small) { display: block; margin-top: 2px; }
  .analysis-report :deep(ul) { padding-left: 1.2em; }
  .analysis-report :deep(li) { padding-left: 0; }
}
</style>
