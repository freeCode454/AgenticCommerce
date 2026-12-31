import type { Asset, CopyContent, RevisionTarget } from '@/types'
import { revisionLabels } from '@/config/workflow'
import { dateText, platformText } from '@/utils/format'

export interface VersionItem {
  platform?: string
  id: string
  task_id: string
  at: string
  target?: RevisionTarget
  restored: boolean
  reason?: 'edit' | 'rerun'
  status: string
}
export interface VersionList {
  items: VersionItem[]
  pinned: VersionItem[]
  total: number
  page: number
  page_size: number
  selection_version: number
  source_version_id?: string | null
  selected_task_id?: string | null
  selected_tasks?: Record<string, string>
}
export interface ContentVersion extends VersionItem {
  copy: CopyContent
  assets: (Asset & { file_id?: string })[]
  review?: { status: string; score: number; passed: number; decision: string }
  fingerprint: string
  can_select: boolean
  blocked?: string
}

export function versionName(item: VersionItem) {
  if (item.reason === 'edit') return '编辑前留档'
  if (item.reason === 'rerun') return '重跑前留档'
  if (item.restored) return '历史副本'
  if (item.target) return '重做' + revisionLabels[item.target]
  return item.status === 'review_required' ? '待复审文案' : '全流程创作'
}

export function versionLabel(item: VersionItem) {
  return platformText(item.platform || 'amazon') + ' · ' + dateText(item.at) + ' · ' + versionName(item) + ' · ' + item.id.slice(2, 8)
}

export function versionStatus(item: ContentVersion) {
  if (item.reason) return '留档'
  if (item.status === 'canceled') return '已取消'
  if (item.review?.status === 'outdated') return '需重新审核'
  if (item.review?.status === 'reviewing') return '审核中'
  if (item.review?.decision === 'rejected') return '人工已驳回'
  if (item.review?.status === 'rejected') return '审核未通过'
  if (item.review?.status === 'passed' && item.review.passed === 1 && item.status === 'completed')
    return item.review.decision === 'approved' ? '人工已批准' : '待人工审核'
  return item.status === 'failed' ? '任务失败' : '待审核'
}

export const copyFields = ['title', 'bullets', 'description', 'keywords'] as const
export const mediaFields = ['main', 'scene', 'detail', 'video'] as const
type CopyKey = typeof copyFields[number]
type MediaKey = typeof mediaFields[number]

export function mediaOf(item: ContentVersion, key: MediaKey) {
  return item.assets.find(a => a.sub_type === (key === 'video' ? 'product_showcase' : key))
}

export function mediaDifference(items: ContentVersion[], key: MediaKey) {
  const [a, b] = items.map(item => mediaOf(item, key))
  if (items.length < 2) return ''
  if (!a || !b) return a || b ? '仅一版有记录' : '均无记录'
  if (!a.file_id || !b.file_id) return '无法核对'
  return a.file_id === b.file_id ? '同一文件' : '不同文件'
}

function lines(item: ContentVersion, key: CopyKey) {
  const value = item.copy[key]
  if (key === 'keywords' && Array.isArray(value)) return [value.join(' · ')]
  return Array.isArray(value) ? value : [value ?? '']
}

// Mark changed words, keeping long or unbroken model output linear in size.
function highlight(text: string, other?: string) {
  if (other === undefined || text === other) return [{ text, changed: false }]
  const tokens = (s: string) => s.match(/[\p{L}\p{N}]+|\s+|[^\s\p{L}\p{N}]/gu) || []
  const a = tokens(text), b = tokens(other)
  let start = 0, end = 0
  const limit = Math.min(a.length, b.length)
  while (start < limit && a[start] === b[start]) start++
  while (end < limit - start && a[a.length - end - 1] === b[b.length - end - 1]) end++
  return [
    { text: a.slice(0, start).join(''), changed: false },
    { text: a.slice(start, a.length - end).join(''), changed: true },
    { text: a.slice(a.length - end).join(''), changed: false },
  ].filter(part => part.text)
}

export function copyRow(items: ContentVersion[], key: CopyKey) {
  const columns = items.map(item => lines(item, key))
  return {
    key, changed: items.length === 2 && JSON.stringify(columns[0]) !== JSON.stringify(columns[1]),
    columns: columns.map((column, i) => column.map((text, line) =>
      highlight(text, columns[1 - i]?.[line] ?? (items.length === 2 ? '' : undefined)))),
  }
}
