export const modelTypes: Record<string, string> = {
  llm: '文案与知识库', image: '图片生成', video: '视频生成',
}
export const vendors: Record<string, { name: string; model: string; embedding: string }> = {
  dashscope: { name: '阿里云百炼', model: 'qwen3.8-flash', embedding: 'text-embedding-v4' },
  siliconflow: { name: '硅基流动', model: 'Qwen/Qwen3.5-4B', embedding: 'BAAI/bge-m3' },
  zhipu: { name: '智谱 AI', model: 'glm-4-flash', embedding: 'embedding-3' },
  openai: { name: 'OpenAI', model: 'gpt-4o-mini', embedding: 'text-embedding-3-small' },
}
export function suggestedModel(type: string, vendor: string) {
  if (type === 'image') return 'qwen-image-2.1-pro'
  if (type === 'video') return 'wan3.0-video-prime'
  return vendors[vendor]?.model || ''
}
