import type { Asset, NodeRun, TaskDetail } from '@/types'
import { archivePath } from '@/utils/archive'
import { revisionLabels, steps } from '@/config/workflow'

export type Fields = Record<string, unknown>
export type Attempt = { id: string; name: string; events: NodeRun[] }
export function isObject(value: unknown): value is Fields {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}
export function fields(value: unknown): Fields {
  return isObject(value) ? value : {}
}
export function present(value: unknown): boolean {
  if (Array.isArray(value)) return value.length > 0
  if (isObject(value)) return Object.keys(value).length > 0
  return value !== null && value !== undefined && value !== ''
}
export function elapsedText(value?: number) {
  if (value == null || !Number.isFinite(value)) return '未记录'
  if (value < 1000) return value + ' 毫秒'
  const tenths = Math.round(value / 100)
  const minutes = Math.floor(tenths / 600)
  const seconds = (tenths % 600) / 10
  if (!minutes) return seconds + ' 秒'
  return seconds ? `${minutes} 分 ${seconds} 秒` : `${minutes} 分钟`
}
export function timestamp(value?: string, full = false) {
  if (!value || !Number.isFinite(Date.parse(value))) return '时间未记录'
  return new Date(value).toLocaleString('zh-CN', {
    ...(full ? { year: 'numeric', month: '2-digit', day: '2-digit' } as const : {}),
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  })
}
export function eventLabel(event: NodeRun, i: number) {
  const result = fields(event.output_data)
  if (event.status === 'running') return i === 0 ? '开始执行' :
    event.node_name === 'video_generator' ? '继续查询视频状态' : '继续执行'
  if (result.status === 'review_error') return '审核服务异常'
  if (event.node_name === 'copy_review') return result.status === 'outdated' ? '文案复审结果已过期' :
    event.status === 'success' ? '文案复审通过' : '文案复审未通过'
  if (result.status === 'rejected' || result.passed === 0) return '审核未通过'
  if (event.status === 'failed') return result.error_code ? '记录失败原因' : '执行失败'
  return event.status === 'success' ? '执行完成' : event.status
}

// Only the current execution is returned. A video poll and the outer failure handler
// can each append a second event, without another paid generation attempt.
export function nodeAttempts(rows: NodeRun[], key: string, report?: TaskDetail['compliance_report']): Attempt[] {
  const groups: Attempt[] = []
  let count = 0, reviews = 0
  for (const row of rows) {
    const review = key === 'quality_reviewer' && row.node_name === 'copy_review'
    if (row.node_name !== key && !review) continue
    const group = groups.at(-1)
    const last = group?.events.at(-1)
    const polling = row.node_name === 'video_generator' && row.status === 'running'
      && last?.status === 'running' && (fields(last.input_data).retry_count ?? 0) === (fields(row.input_data).retry_count ?? 0)
    const failureDetail = last?.status === 'failed' && row.status === 'failed'
      && !!fields(last.output_data).error_code && !present(row.input_data) && !fields(row.output_data).error_code
    if (!review && group && last?.node_name === key && last.execution_id === row.execution_id &&
        ((last.status === 'running' && row.status !== 'running') || polling || failureDetail)) {
      group.events.push(row)
    } else {
      groups.push({
        id: row.id || key + '-' + groups.length,
        name: review ? '文案复审 ' + (++reviews) : '第 ' + (++count) + ' 次执行',
        events: [row],
      })
    }
  }
  groups.reverse()
  if (key === 'quality_reviewer' && report) {
    // A late review of an older draft is still useful for the log, but must not
    // override the review that actually applies to the task.
    const current = report.id && ['passed', 'rejected', 'review_error'].includes(report.status || '')
      ? groups.findIndex(({ events }) => events[0].node_name === 'copy_review'
        && fields(events[0].output_data).report_id === report.id)
      : -1
    const index = current >= 0 ? current : groups.findIndex(({ events }) => events[0].node_name === key)
    if (index > 0) groups.unshift(...groups.splice(index, 1))
  }
  return groups
}

export function videoDuration(events: NodeRun[]) {
  if (events.length < 2 || events[0].node_name !== 'video_generator') return ''
  const last = events.at(-1)
  if (last?.status === 'running') return ''
  const start = Date.parse(events[0].create_time || '')
  const end = Date.parse(last?.create_time || '')
  return end >= start ? elapsedText(end - start) : ''
}

export function effectiveRecord(events: NodeRun[]): NodeRun | undefined {
  const last = events.at(-1)
  if (last?.status === 'failed') {
    return events.find((item) => item.status === 'failed' && fields(item.output_data).error_code) || last
  }
  return last
}

export function displayStatus(record: NodeRun | undefined, key: string, detail: TaskDetail) {
  if (record && record.status !== 'running') return record.status
  const task = detail.task
  if (key === task.current_node) {
    if (task.status === 'canceled' || task.status === 'failed') return task.status
    if (task.status === 'running' || task.status === 'retrying') return 'running'
  }
  if (record?.status === 'running') return 'incomplete'
  return 'pending'
}

export const statusText: Record<string, string> = {
  success: '已完成', failed: '执行失败', running: '执行中', canceled: '已取消',
  pending: '暂无记录', incomplete: '无结束记录',
}

export const remoteStatuses: Record<string, string> = {
  submitting: '正在提交', submitted: '已提交', pending: '排队中', running: '生成中',
  succeeded: '已生成', failed: '生成失败', canceled: '已取消', unknown: '已过期或不可查询',
  submission_unknown: '提交结果待核实',
}

// Only preview the current task's media. Log URLs are redacted text, never a source for requests.
export function traceMedia(detail: TaskDetail, record: NodeRun | undefined, attempt: number): Asset[] {
  if (record?.status !== 'success' || attempt !== (detail.task.retry_count ?? 0)) return []
  const data = fields(record.output_data)
  const video = record.node_name === 'video_generator'
  if (!video && record.node_name !== 'image_generator') return []
  const items = video ? [data] : Array.isArray(data.assets) ? data.assets.map(fields) : []
  return items.flatMap((item) => {
    if (!item.sub_type || !item.url || typeof item.url !== 'string') return []
    const candidates = detail.assets.filter((asset) =>
      asset.type === (video ? 'video' : 'image') && asset.sub_type === item.sub_type)
    const asset = candidates[0]
    if (!asset?.url || candidates.length !== 1) return []
    if (archivePath(asset.url) || asset.url.split(/[?#]/)[0] === item.url.split(/[?#]/)[0]) return [asset]
    return []
  })
}

function parseMessages(value: unknown) {
  if (!Array.isArray(value)) return value
  return value.map((item: unknown) => {
    if (!isObject(item) || typeof item.content !== 'string') return item
    try {
      const payload = JSON.parse(item.content)
      if (isObject(payload)) return { ...item, content: payload }
    } catch { /* Plain text prompt */ }
    return item
  })
}

export function attemptInput(events: NodeRun[]): unknown {
  const values = events.map((event) => event.input_data).filter(present)
  if (!values.every(isObject)) return values.at(-1)
  const input = Object.assign(Object.create(null), ...values) as Fields
  if (input.messages) {
    input.messages = parseMessages(input.messages)
    // The exact user prompt already contains this context. Show it once, without
    // hiding the original records in the raw log.
    if (Array.isArray(input.messages)) {
      for (const msg of input.messages) {
        const payload = fields(fields(msg).content)
        if (isObject(payload.context)) {
          for (const key of Object.keys(payload.context)) {
            if (JSON.stringify(input[key]) === JSON.stringify(payload.context[key])) delete input[key]
          }
        }
      }
    }
  }
  return input
}

export function attemptOutput(record?: NodeRun) {
  const value = record?.output_data
  if (!isObject(value)) return value
  const output = { ...value }
  if (output.title && output.bullets) delete output.raw_content
  if (isObject(output.visual_design) && output.prompts) {
    const design = { ...output.visual_design }
    delete design.prompt_plan
    output.visual_design = design
  }
  return output
}

export function modelText(events: NodeRun[], record?: NodeRun) {
  const output = fields(record?.output_data)
  const asset = Array.isArray(output.assets) ? fields(output.assets[0]) : output
  const provider = events.find((item) => item.model_info?.service)?.model_info?.service
  const model = record?.model_info?.model || events.find((item) => item.model_info?.model)?.model_info?.model
    || output.model_used || fields(asset.meta).model
  return [provider, typeof model === 'string' && model].filter(Boolean).join(' · ')
}

const names: Record<string, string> = {
  revision_target: '重做范围', revision_instruction: '调整要求', previous_copy: '原文案',
  sku_id: '商品 ID', sku_code: '商品编码', sku_name: '商品名称', target_agents: '后续节点',
  config: '任务配置', name: '商品名称', category: '商品类目', code: '商品编码', specs: '规格参数',
  title: '标题', bullets: '五点描述', description: '商品描述', keywords: '关键词', raw_content: '模型原文',
  model_llm: '文案模型类型', model_image: '图片模型类型', model_video: '视频模型类型',
  max_retries: '重试上限', platform: '目标平台', target_platform: '目标平台', requested_ratio: '请求宽高比', language: '内容语言', media_type: '生成内容',
  system_prompt_loaded: '已加载系统提示词', status: '状态', analysis_text: '需求分析报告',
  has_rag: '已提供知识片段', rag_source_count: '知识片段数量', rag_status: '知识库检索',
  knowledge: '企业知识片段', rag_sources: '文档来源', chunk_index: '片段序号',
  model_used: '使用模型', cost: '预估费用（USD）', messages: '模型消息', retry_count: '此前重试次数',
  product_facts: '商品事实', requirement_analysis: '需求分析', review_feedback: '上轮审核反馈',
  target: '创作目标', context: '创作上下文', copywriting: '文案内容', media_requirements: '素材要求',
  output_schema: '输出格式要求', prompts: '生成提示词', visual_design: '视觉方案',
  main_image: '主图提示词', scene_image: '场景图提示词', detail_image: '细节图提示词',
  video_storyboard: '视频分镜', image_count: '图片数量', video_duration: '视频时长（秒）',
  video_duration_seconds: '视频时长（秒）', video_aspect_ratio: '视频宽高比', prompt_plan: '提示词方案',
  sub_types: '图片类型', size: '分辨率', n: '每种生成数量', assets: '图片明细',
  type: '素材类型', sub_type: '素材用途', prompt: '生成提示词', url: '素材地址', is_mock: '模拟素材',
  meta: '素材参数', model: '模型', duration: '时长（秒）', aspect_ratio: '宽高比', fps: '帧率',
  ref_image: '使用参考图', billing_status: '计费状态', expires_at: '到期时间', score: '审核评分',
  passed: '审核通过', dimensions: '分项评分', violations: '问题项', suggestions: '改进建议',
  round: '审核轮次', report_id: '审核报告 ID', brand_consistency: '品牌一致性',
  platform_compliance: '平台合规性', readability: '可读性', error_code: '错误代码',
  error_message: '错误原因', error: '错误信息', content: '消息内容', role: '角色', resumed: '从断点继续',
  embedding_model: '向量模型', search_query: '检索词', video_ready: '已有视频',
}
const values: Record<string, string> = {
  main: '主图', scene: '场景图', detail: '细节图', product_showcase: '商品展示视频',
  en: '英文', amazon: 'Amazon', shopify: 'Shopify', tiktok: 'TikTok Shop', both: '图片和视频', video: '视频', image: '图片',
  initialized: '已初始化', no_searchable_chunks: '暂无可检索知识', searched: '已检索',
  passed: '已通过', rejected: '未通过', review_error: '审核异常', outdated: '已过期',
  not_reported: '厂商未提供费用', system: '系统提示词', user: '用户输入', assistant: '模型回复',
}
export function fieldName(key: string) {
  return Object.hasOwn(names, key) ? names[key] : key
}
export function displayValue(value: unknown, key: string): string {
  if (key === 'revision_target' && typeof value === 'string' && Object.hasOwn(revisionLabels, value))
    return revisionLabels[value as keyof typeof revisionLabels]
  if (value == null || value === '') return '未记录'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (['is_mock', 'passed'].includes(key) && (value === 0 || value === 1)) return value ? '是' : '否'
  if (key === 'expires_at') return timestamp(String(value), true)
  if (key === 'target_agents') return steps.find((step) => step.key === value)?.name || String(value)
  if (['status', 'role', 'sub_type', 'sub_types', 'type', 'platform', 'target_platform', 'language', 'media_type', 'rag_status',
    'billing_status'].includes(key) && typeof value === 'string' && Object.hasOwn(values, value)) return values[value]
  return String(value)
}
