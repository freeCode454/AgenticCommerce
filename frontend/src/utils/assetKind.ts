import type { Asset } from '@/types'

export function assetKind(asset: Asset) {
  return (
    (
      {
        main: '商品主图',
        scene: '场景图',
        detail: '细节图',
        product_showcase: '展示视频',
      } as Record<string, string>
    )[asset.sub_type || ''] || (asset.type === 'video' ? '视频' : '图片')
  )
}
