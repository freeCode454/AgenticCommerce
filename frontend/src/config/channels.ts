export const channels = [
  { id: 'amazon', name: 'Amazon', description: '突出商品规格和购买要点', video: '16:9 横屏' },
  { id: 'shopify', name: 'Shopify', description: '面向独立站，突出使用场景和品牌表达', video: '16:9 横屏' },
  { id: 'tiktok', name: 'TikTok Shop', description: '短句呈现卖点，用产品演示开场', video: '9:16 竖屏' },
] as const
export type Channel = typeof channels[number]['id']
export const findChannel = (value: unknown) => channels.find(item => item.id === value)
