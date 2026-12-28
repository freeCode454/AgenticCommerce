<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useResource } from '@/composables/useResource'
import type { Task, Sku, Asset, CostSummary, PageData } from '@/types'
import { dateText, moneyText, numberText, platformText } from '@/utils/format'
import { assetKind } from '@/utils/assetKind'
import PageHeading from '@/components/ui/PageHeading.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageState from '@/components/ui/PageState.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import TaskCreateDialog from '@/components/ui/TaskCreateDialog.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import AssetPreviewDialog from '@/components/ui/AssetPreviewDialog.vue'
import MetricArt from '@/components/ui/MetricArt.vue'
import TaskDistribution from '@/components/ui/TaskDistribution.vue'

const router = useRouter()
const showCreate = ref(false)
const selected = ref<Asset | null>(null)
const today = new Intl.DateTimeFormat('zh-CN', {
  month: 'long', day: 'numeric', weekday: 'long',
}).format(new Date())
const tasks = useResource<PageData<Task>>('/tasks?page=1&page_size=5')
const products = useResource<PageData<Sku>>('/skus?page=1&page_size=12')
const assets = useResource<PageData<Asset>>('/assets?page=1&page_size=4')
const cost = useResource<CostSummary>('/audit/costs')
const sources = [tasks, products, assets, cost]
const unavailable = computed(() => sources.filter((source) => source.error.value))
const loading = computed(() => sources.some((source) => source.loading.value))
function refresh() {
  for (const source of sources) void source.reload()
}
const photos = computed(() => new Map(products.data.value?.items.map((sku) => [sku.id, sku.images?.[0]])))
const recentTasks = computed(() => tasks.data.value?.items || [])
const recentAssets = computed(() => assets.data.value?.items || [])
const metrics = computed(() => [
  { label: '商品总数', value: products.data.value?.total, unit: '件', path: '/skus', art: 'box', source: products },
  { label: '生成任务', value: tasks.data.value?.total, unit: '项', path: '/tasks', art: 'layers', source: tasks },
  { label: '已生成素材', value: assets.data.value?.total, unit: '份', path: '/assets', art: 'image', source: assets },
  { label: '累计预估费用', value: cost.data.value?.total_cost_usd, unit: '', path: '/audit', art: 'wallet', source: cost },
])
const shortcuts = [
  { name: '新建批次', path: '/batches?new=1', icon: 'grid' },
  { name: '审核中心', path: '/compliance', icon: 'shield' },
  { name: '交付中心', path: '/packages', icon: 'download' },
  { name: '品牌知识库', path: '/knowledge', icon: 'book' },
]
</script>
<template>
  <PageHeading title="工作台">
    <template #context>
      <span class="dashboard-date"><AppIcon name="calendar" :size="16" />{{ today }}</span>
    </template>
    <RouterLink class="btn btn-secondary" to="/skus?new=1">
      <AppIcon name="box" :size="17" />录入商品
    </RouterLink>
    <button class="btn btn-primary" @click="showCreate = true">
      <AppIcon name="plus" :size="18" />新建生成任务
    </button>
  </PageHeading>
  <div v-if="unavailable.length" class="notice notice-warning" role="alert">
    <AppIcon name="warning" />
    <span>部分数据暂不可用，已保留可用内容。</span>
    <button class="text-button" :disabled="loading" @click="refresh">重新加载</button>
  </div>
  <section class="metrics-grid" aria-label="工作空间概览">
    <RouterLink
      v-for="metric in metrics"
      :key="metric.path"
      class="metric"
      :class="{ 'metric-long': metric.value != null && (metric.unit ? numberText(metric.value) : moneyText(metric.value)).length > 8 }"
      :to="metric.path"
    >
      <MetricArt :name="metric.art" />
      <div class="metric-top">{{ metric.label }}</div>
      <div class="metric-number" :aria-busy="metric.source.loading.value">
        <template v-if="metric.source.loading.value">—</template>
        <span v-else-if="metric.source.error.value || metric.value == null" class="metric-unavailable">暂不可用</span>
        <template v-else>
          {{ metric.unit ? numberText(metric.value) : moneyText(metric.value) }}
          <small v-if="metric.unit">{{ metric.unit }}</small>
        </template>
      </div>
    </RouterLink>
  </section>
  <div class="dashboard-columns">
    <section class="panel recent-tasks">
      <header class="panel-heading">
        <h2>最近任务</h2>
        <div class="row">
          <button class="icon-button" aria-label="刷新工作台" title="刷新工作台" :disabled="loading" @click="refresh">
            <AppIcon name="refresh" :size="16" />
          </button>
          <RouterLink class="text-button" to="/tasks">全部任务<AppIcon name="arrow-right" :size="15" /></RouterLink>
        </div>
      </header>
      <PageState
        :loading="tasks.loading.value"
        :error="tasks.error.value"
        :error-code="tasks.errorCode.value"
        :empty="!recentTasks.length"
        title="还没有生成任务"
        :description="products.data.value?.total === 0 ? '先录入商品资料，再生成英文文案、图片和视频。' : '选择已有商品，生成英文文案、图片和视频。'"
        @retry="tasks.reload()"
      >
        <template #action>
          <RouterLink v-if="products.data.value?.total === 0" class="btn btn-secondary" to="/skus?new=1">录入第一个商品</RouterLink>
          <button v-else class="btn btn-secondary" @click="showCreate = true">选择商品</button>
        </template>
        <div class="recent-heading" aria-hidden="true">
          <span>商品信息</span><span>目标平台</span><span>创建时间</span><span>任务状态</span>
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
            <span>{{ task.sku_code || task.sku_id }}</span>
          </div>
          <span class="recent-platform">{{ platformText(task.config?.platform) }}</span>
          <time class="recent-time" :datetime="task.create_time">{{ dateText(task.create_time) }}</time>
          <StatusBadge :status="task.status" />
          <AppIcon name="chevron-right" :size="16" />
        </RouterLink>
      </PageState>
    </section>
    <aside class="dashboard-aside">
      <TaskDistribution
        :tasks="recentTasks"
        :loading="tasks.loading.value"
        :error="Boolean(tasks.error.value)"
      />
      <section class="panel shortcuts">
        <h2>快捷操作</h2>
        <div>
          <RouterLink v-for="action in shortcuts" :key="action.path" :to="action.path">
            <AppIcon :name="action.icon" :size="19" />{{ action.name }}
          </RouterLink>
        </div>
      </section>
    </aside>
  </div>
  <section class="panel recent-assets">
    <header class="panel-heading">
      <h2>最新素材</h2>
      <RouterLink class="text-button" to="/assets">全部素材<AppIcon name="arrow-right" :size="15" /></RouterLink>
    </header>
    <PageState
      :loading="assets.loading.value"
      :error="assets.error.value"
      :error-code="assets.errorCode.value"
      :empty="!recentAssets.length"
      title="暂无素材"
      description="任务产出的图片和视频会自动显示在这里。"
      icon="image"
      @retry="assets.reload()"
    >
      <div class="recent-gallery">
        <button v-for="asset in recentAssets" :key="asset.id" @click="selected = asset">
          <MediaPreview :src="asset.url" :type="asset.type" compact alt="" />
          <span><AppIcon :name="asset.type === 'video' ? 'video' : 'image'" :size="14" />{{ asset.is_mock ? '示例 · ' : '' }}{{ assetKind(asset) }}</span>
          <strong>{{ asset.sku_name || asset.sku_code || assetKind(asset) }}</strong>
        </button>
      </div>
    </PageState>
  </section>
  <AssetPreviewDialog v-if="selected" :selected="selected" @close="selected = null" />
  <TaskCreateDialog
    v-if="showCreate"
    v-model="showCreate"
    @created="router.push('/workbench/' + $event)"
  />
</template>
