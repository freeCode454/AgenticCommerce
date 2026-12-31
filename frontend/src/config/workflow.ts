import type { RevisionTarget } from '@/types'

export const revisionLabels: Record<RevisionTarget, string> = {
  copy: '整份文案', title: '商品标题', bullets: '五点描述', description: '商品描述', keywords: '关键词',
  main: '商品主图', scene: '场景图', detail: '细节图', video: '展示视频',
}
export const imageTargets: RevisionTarget[] = ['main', 'scene', 'detail']
export function resultTab(target: RevisionTarget) {
  return target === 'video' ? 'videos' : imageTargets.includes(target) ? 'images' : 'copy'
}
export function taskSteps(target?: RevisionTarget, restored = false) {
  if (restored) return steps.filter(step => step.key === 'quality_reviewer').map(step => ({
    ...step, description: '历史副本沿用原内容。仅在主动发起文案复审后记录审核结果。',
  }))
  if (!target) return steps
  const generation = { videos: 'video_generator', images: 'image_generator', copy: 'creative_planner' }[resultTab(target)]
  return steps.filter(step => step.key === generation || step.key === 'quality_reviewer')
    .map(step => step.key === generation
      ? { ...step, description: '本次只重做' + revisionLabels[target] + '，其余内容沿用原任务。' }
      : step)
}

export const steps = [
  { key: 'orchestrator', name: '任务准备', icon: 'layers', description: '读取商品资料，确认目标平台、语言和生成设置。' },
  { key: 'requirement_analyzer', name: '需求分析', icon: 'search', description: '结合商品资料和品牌知识，分析受众、卖点与关键词。' },
  { key: 'creative_planner', name: '文案创作', icon: 'file', description: '根据商品事实和需求分析，撰写标题、卖点、描述与关键词。' },
  { key: 'visual_designer', name: '视觉设计', icon: 'spark', description: '为主图、场景图、细节图与视频准备提示词和分镜。' },
  { key: 'image_generator', name: '图片生成', icon: 'image', description: '根据视觉方案生成商品主图、场景图和细节图。' },
  { key: 'video_generator', name: '视频生成', icon: 'video', description: '根据分镜和参考图提交视频生成请求，并查询生成结果。' },
  { key: 'quality_reviewer', name: '质量审核', icon: 'shield', description: '核对文案与商品事实、合规要求和素材完整性。' },
]

export function stageName(key?: string) {
  return steps.find((step) => step.key === key)?.name || (key === 'copy_review' ? '文案复审' : '')
}
