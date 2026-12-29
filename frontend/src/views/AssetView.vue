<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useCollection } from '@/composables/useCollection'
import { dateText } from '@/utils/format'
import type { Asset } from '@/types'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import AssetPreviewDialog from '@/components/ui/AssetPreviewDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { assetKind as kind } from '@/utils/assetKind'
const type = useRoute().query.type
const list = useCollection<Asset>('/assets', 12, {
  type: type === 'image' || type === 'video' ? type : '',
  sub_type: '',
})
const selected = ref<Asset | null>(null)
const views = computed(() => [
  { key: 'main', title: '商品主图', type: 'image' },
  { key: 'scene', title: '场景图', type: 'image' },
  { key: 'detail', title: '细节图', type: 'image' },
  { key: 'product_showcase', title: '展示视频', type: 'video' },
].filter((view) => !list.params.type || view.type === list.params.type))
function changeType() {
  if (!views.value.some((view) => view.key === list.params.sub_type)) list.params.sub_type = ''
  void list.reload(true)
}
</script>
<template>
  <PageHeading
    title="素材库"
    description="按类型和视角查找图片与视频，预览或下载原文件。"
  />
  <div class="toolbar">
    <div class="filter-group">
      <label for="asset-type">素材类型</label>
      <select
        id="asset-type"
        v-model="list.params.type"
        class="form-select"
        @change="changeType"
      >
        <option value="">全部类型</option>
        <option value="image">图片</option>
        <option value="video">视频</option>
      </select>
    </div>
    <div class="filter-group">
      <label for="asset-view">素材视角</label>
      <select
        id="asset-view"
        v-model="list.params.sub_type"
        class="form-select"
        @change="list.reload(true)"
      >
        <option value="">全部视角</option>
        <option v-for="view in views" :key="view.key" :value="view.key">{{ view.title }}</option>
      </select>
    </div>
    <button v-if="!list.error" class="btn btn-secondary" :disabled="list.loading" @click="list.reload()">
      <AppIcon name="refresh" :size="16" />
      刷新
    </button>
  </div>
  <PageState
    :loading="list.loading"
    :error="list.error"
    :error-code="list.errorCode"
    :empty="!list.items.length"
    title="暂无匹配素材"
    description="调整筛选条件，或在商品资料中创建一次生成任务。"
    icon="image"
    @retry="list.reload()"
  >
    <div class="media-grid">
      <article v-for="asset in list.items" :key="asset.id" class="media-card">
        <div class="media-open">
          <MediaPreview :src="asset.url" :type="asset.type" :alt="asset.sku_name || kind(asset)" />
        </div>
        <div class="media-card-body">
          <div class="row between">
            <span class="badge badge-neutral">{{ kind(asset) }}</span>
            <span v-if="asset.is_mock" class="badge badge-warning">示例素材</span>
          </div>
          <h3 class="mt-3">{{ asset.sku_name || '未关联商品名称' }}</h3>
          <p>
            {{ asset.sku_code || asset.sku_id }} ·
            {{ dateText(asset.create_time) }}
          </p>
          <button class="text-button mt-3" @click="selected = asset">
            查看素材
            <AppIcon name="arrow-right" :size="14" />
          </button>
        </div>
      </article>
    </div>
  </PageState>
  <PaginationBar
    :page="list.page"
    @change="list.page = $event"
    :total="list.total"
    :size="list.size"
    :loading="list.loading"
    :has-more="list.hasMore"
  />
  <AssetPreviewDialog v-if="selected" :selected="selected" @close="selected = null" />
</template>
