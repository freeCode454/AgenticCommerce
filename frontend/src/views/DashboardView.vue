<script setup lang="ts">
import { computed, ref } from 'vue'
import { useResource } from '@/composables/useResource'
import { stageName } from '@/config/workflow'
import type { Task, Sku, Asset, CostSummary, PageData } from '@/types'
import { dateText, moneyText, numberText, platformText } from '@/utils/format'
import { assetKind } from '@/utils/assetKind'
import PageHeading from '@/components/ui/PageHeading.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageState from '@/components/ui/PageState.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import AssetPreviewDialog from '@/components/ui/AssetPreviewDialog.vue'
import MetricArt from '@/components/ui/MetricArt.vue'
import TaskDistribution from '@/components/ui/TaskDistribution.vue'

const selected = ref<Asset | null>(null)
const today = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', weekday: 'long',
}).format(new Date())
const tasks = useResource<PageData<Task>>('/tasks?page=1&page_size=5')
const products = useResource<PageData<Sku>>('/skus?page=1&page_size=12')
const assets = useResource<PageData<Asset>>('/assets?page=1&page_size=4')
const cost = useResource<CostSummary>('/audit/costs')
const sources = [tasks, products, assets, cost]
const failedSources = computed(() => sources.filter((source) => source.error.value))
const retryable = computed(() => failedSources.value.filter((source) => source.errorCode.value !== 403))
const loading = computed(() => sources.some((source) => source.loading.value))
function refresh() {
  const targets = retryable.value.length ? retryable.value : sources.filter((source) => !source.error.value)
  for (const source of targets) void source.reload()
}
const photos = computed(() => new Map(products.data.value?.items.map((sku) => [sku.id, sku.images?.[0]])))
const recentTasks = computed(() => tasks.data.value?.items || [])
const recentAssets = computed(() => assets.data.value?.items || [])
const metrics = computed(() => [
  { label: '商品总数', value: products.data.value?.total, unit: '件', art: 'box', source: products },
  { label: '生成任务', value: tasks.data.value?.total, unit: '项', art: 'layers', source: tasks },
  { label: '已生成素材', value: assets.data.value?.total, unit: '份', art: 'image', source: assets },
  { label: '累计预估费用', value: cost.data.value?.total_cost_usd, unit: '', art: 'wallet', source: cost },
])
const productsReady = computed(() => !products.loading.value && !products.error.value)
const emptyWorkspace = computed(() => productsReady.value && products.data.value?.total === 0)
</script>
<template>
  <PageHeading title="工作台" class="dashboard-heading">
    <template #context>
      <span class="dashboard-date"><AppIcon name="calendar" :size="16" />{{ today }}</span>
    </template>
    <button v-if="!retryable.length && failedSources.length < sources.length" class="btn btn-secondary btn-sm" aria-label="刷新工作台" :disabled="loading" @click="refresh">
      <AppIcon name="refresh" :size="16" />刷新
    </button>
  </PageHeading>
  <div v-if="failedSources.length" class="notice notice-warning" role="alert">
    <AppIcon name="warning" />
    <span v-if="!retryable.length">{{ failedSources.length === sources.length ? '暂无权限查看工作台数据。' : '部分数据暂无查看权限。' }}</span>
    <span v-else>{{ failedSources.length === sources.length ? '工作台暂时无法加载。' : '部分数据暂不可用，已保留可用内容。' }}</span>
    <button v-if="retryable.length" class="text-button" :disabled="loading" @click="refresh">重新加载</button>
  </div>
  <section class="metrics-grid dashboard-metrics" aria-label="工作空间概览">
    <article
      v-for="metric in metrics"
      :key="metric.art"
      class="metric"
      :class="{ 'metric-long': metric.value != null && (metric.unit ? numberText(metric.value) : moneyText(metric.value)).length > 8 }"
    >
      <MetricArt :name="metric.art" />
      <div class="metric-top">{{ metric.label }}</div>
      <div class="metric-number" :aria-busy="metric.source.loading.value">
        <template v-if="metric.source.loading.value">—</template>
        <span v-else-if="metric.source.errorCode.value === 403" class="metric-unavailable">无查看权限</span>
        <span v-else-if="metric.source.error.value || metric.value == null" class="metric-unavailable">暂不可用</span>
        <template v-else>
          {{ metric.unit ? numberText(metric.value) : moneyText(metric.value) }}
          <small v-if="metric.unit">{{ metric.unit }}</small>
        </template>
      </div>
    </article>
  </section>
  <div class="dashboard-columns">
    <section class="panel recent-tasks">
      <header class="panel-heading">
        <h2>最近任务</h2>
        <TaskDistribution v-if="!tasks.loading.value && !tasks.error.value && recentTasks.length > 1" :tasks="recentTasks" />
      </header>
      <PageState
        :loading="tasks.loading.value"
        :error="tasks.error.value"
        :error-code="tasks.errorCode.value"
        :empty="!recentTasks.length"
        title="还没有生成任务"
        :description="emptyWorkspace ? '先录入商品资料，再生成英文文案、图片和视频。' : '创建任务后，可以在这里查看进度和结果。'"
        :show-retry="false"
      >
        <template v-if="productsReady" #action>
          <RouterLink class="btn btn-primary" :to="emptyWorkspace ? '/skus?new=1' : '/tasks?new=1'">
            <AppIcon name="plus" :size="17" />{{ emptyWorkspace ? '录入第一个商品' : '新建任务' }}
          </RouterLink>
        </template>
        <div class="recent-heading" aria-hidden="true">
          <span>商品信息</span><span>执行节点</span><span>创建时间</span><span>任务状态</span>
        </div>
        <RouterLink
          v-for="task in recentTasks"
          :key="task.id"
          class="recent-row"
          :to="'/workbench/' + task.id"
        >
          <span class="product-thumb">
            <MediaPreview :src="photos.get(task.sku_id)" alt="" compact />
          </span>
          <div class="recent-name">
            <strong :title="task.sku_name">{{ task.sku_name || '未命名商品' }}</strong>
            <span>{{ task.sku_code || task.sku_id }}<template v-if="task.config?.platform"> · {{ platformText(task.config.platform) }}</template></span>
          </div>
          <span class="recent-step">{{ stageName(task.current_node) || '—' }}</span>
          <time class="recent-time" :datetime="task.create_time">{{ dateText(task.create_time) }}</time>
          <StatusBadge :status="task.status" />
          <AppIcon name="chevron-right" :size="16" />
        </RouterLink>
      </PageState>
    </section>
    <section class="panel recent-assets">
      <header class="panel-heading">
        <h2>最新素材</h2>
      </header>
      <PageState
        :loading="assets.loading.value"
        :error="assets.error.value"
        :error-code="assets.errorCode.value"
        :empty="!recentAssets.length"
        title="暂无素材"
        description="生成的图片和视频会自动显示在这里。"
        icon="image"
        :show-retry="false"
      >
        <div class="recent-gallery">
          <button v-for="asset in recentAssets" :key="asset.id" @click="selected = asset">
            <MediaPreview :src="asset.url" :type="asset.type" compact alt="" />
            <span><AppIcon :name="asset.type === 'video' ? 'video' : 'image'" :size="14" />{{ asset.is_mock ? '示例 · ' : '' }}{{ assetKind(asset) }}</span>
            <strong>{{ asset.sku_name || asset.sku_code || '未关联商品' }}</strong>
          </button>
        </div>
      </PageState>
    </section>
  </div>
  <AssetPreviewDialog v-if="selected" :selected="selected" @close="selected = null" />
</template>
