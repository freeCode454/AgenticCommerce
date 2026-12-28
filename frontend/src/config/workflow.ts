export const steps = [
  { key: 'orchestrator', name: '任务准备' },
  { key: 'requirement_analyzer', name: '需求分析' },
  { key: 'creative_planner', name: '文案创作' },
  { key: 'visual_designer', name: '视觉设计' },
  { key: 'image_generator', name: '图片生成' },
  { key: 'video_generator', name: '视频生成' },
  { key: 'quality_reviewer', name: '质量审核' },
]

export function stageName(key?: string) {
  return steps.find((step) => step.key === key)?.name || (key === 'copy_review' ? '文案复审' : '')
}
