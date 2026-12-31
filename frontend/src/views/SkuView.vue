<script setup lang="ts">
import { ref, watch, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import client from '@/api/client'
import { useCollection } from '@/composables/useCollection'
import { useUiStore } from '@/stores/ui'
import { useUserStore } from '@/stores/user'
import AssignProductDialog from '@/components/ui/AssignProductDialog.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { accountName, errorMessage, safeUrl, platformText } from '@/utils/format'
import type { Sku, ApiResponse } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import MediaPreview from '@/components/ui/MediaPreview.vue'
import TaskCreateDialog from '@/components/ui/TaskCreateDialog.vue'
const user = useUserStore()
const assignment = ref<Sku>()
const mine = ref(false)
const route = useRoute(),
  router = useRouter(),
  ui = useUiStore(),
  list = useCollection<Sku>('/skus', 9)
const compact = ref(localStorage.getItem('ac-product-view') === 'list')
watch(compact, (value) => localStorage.setItem('ac-product-view', value ? 'list' : 'cards'))
const query = ref(''),
  category = ref(''),
  showForm = ref(false),
  editing = ref<Sku | null>(null),
  busy = ref(false),
  extracting = ref(false),
  formError = ref(''),
  creation = ref(false),
  chosen = ref<Sku>()
const form = ref({
    code: '',
    name: '',
    category: '户外运动',
    description: '',
    images: '',
  }),
  specs = ref<{ key: string; value: string }[]>([])
let debounce: ReturnType<typeof setTimeout> | undefined
function resetFilters() {
  query.value = ''
  category.value = ''
  mine.value = false
}
watch([query, category, mine], ([term, type, own], [, previousType, previousOwn]) => {
  clearTimeout(debounce)
  const apply = () => {
    list.params.q = term.trim() || undefined
    list.params.category = type || undefined
    list.params.mine = own ? 'true' : undefined
    void list.reload(true)
  }
  if (type !== previousType || own !== previousOwn || !term) apply()
  else debounce = setTimeout(apply, 300)
})
onUnmounted(() => clearTimeout(debounce))
function selections(sku: Sku) {
  return Object.entries(sku.selected_tasks || (sku.selected_task_id ? { amazon: sku.selected_task_id } : {}))
}
function open(sku?: Sku) {
  editing.value = sku || null
  form.value = {
    code: sku?.code || '',
    name: sku?.name || '',
    category: sku?.category || '户外运动',
    description: sku?.description || '',
    images: (sku?.images || []).join('\n'),
  }
  specs.value = Object.entries(sku?.specs || {}).map(([key, value]) => ({
    key,
    value: String(value),
  }))
  formError.value = ''
  showForm.value = true
}
watch(
  () => route.query.new,
  (value) => {
    if (value === '1') {
      open()
      void router.replace('/skus')
    }
  },
  { immediate: true },
)
function generateCode() {
  form.value.code = 'SKU-' + crypto.randomUUID().slice(0, 8).toUpperCase()
}
function addTemplates() {
  const labels: Record<string, string[]> = {
    户外运动: ['材质', '重量', '尺寸'],
    数码配件: ['型号', '尺寸', '电池容量'],
    家居生活: ['材质', '尺寸', '容量'],
  }
  for (const key of labels[form.value.category] || ['材质', '尺寸'])
    if (!specs.value.some((row) => row.key === key)) specs.value.push({ key, value: '' })
}
async function extract() {
  if (extracting.value || busy.value) return
  if (!form.value.description.trim()) {
    formError.value = '先填写商品描述，再使用 AI 提取。'
    return
  }
  if (
    !(await ui.confirm(
      '使用 AI 提取规格',
      '将调用模型分析商品描述，可能产生费用。提取结果仍需你核对。',
      '提取规格',
    ))
  )
    return
  extracting.value = true
  formError.value = ''
  try {
    const response = await client.post<ApiResponse<Record<string, unknown>>>(
      '/skus/extract-specs',
      { description: form.value.description },
    )
    const extracted = Object.entries(response.data.data || {}).map(([key, value]) => ({
      key,
      value: String(value),
    }))
    if (!extracted.length) {
      ui.notify('没有提取到明确规格，已保留原有填写内容。', 'info')
      return
    }
    const existing = new Map(specs.value.filter((row) => row.key.trim()).map((row) => [row.key.trim(), row]))
    for (const row of extracted) {
      const current = existing.get(row.key.trim())
      if (!current) specs.value.push(row)
      else if (!current.value.trim()) current.value = row.value
    }
    ui.notify('已补充提取结果，原有规格值已保留，请核对后保存。')
  } catch (cause) {
    formError.value = errorMessage(cause)
  } finally {
    extracting.value = false
  }
}
async function save() {
  if (busy.value || extracting.value) return
  formError.value = ''
  if (!form.value.code.trim() || !form.value.name.trim()) {
    formError.value = '请填写商品编码和名称，不能只填写空格。'
    return
  }
  const values: Record<string, string> = {}
  for (const row of specs.value) {
    const key = row.key.trim(),
      value = row.value.trim()
    if (!key && !value) continue
    if (!key || !value) {
      formError.value = '请补全规格名称和数值，或删除空行。'
      return
    }
    if (key in values) {
      formError.value = '规格名称重复，请合并后保存。'
      return
    }
    values[key] = value
  }
  const images = form.value.images
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean)
  if (images.some((url) => !safeUrl(url))) {
    formError.value = '请填写有效的 HTTP 或 HTTPS 图片地址。'
    return
  }
  busy.value = true
  try {
    const payload = {
      name: form.value.name.trim(),
      category: form.value.category,
      description: form.value.description,
      specs: values,
      images,
    }
    const sku = editing.value
    if (sku) {
      const hasChanges = payload.name !== sku.name || payload.category !== sku.category ||
        payload.description !== (sku.description || '') || JSON.stringify(images) !== JSON.stringify(sku.images || []) ||
        Object.keys(values).length !== Object.keys(sku.specs || {}).length ||
        Object.entries(values).some(([k, v]) => v !== String(sku.specs?.[k] ?? ''))
      if (!hasChanges) {
        showForm.value = false
        return
      }
      if (selections(sku).length && !await ui.confirm(
        '更新商品并取消采用',
        '商品资料将发生变化，' + selections(sku).map(([key]) => platformText(key)).join('、') +
          ' 的团队版本标记会一并移除。旧内容和审核记录都会保留。',
        '确认更新',
      )) return
      await client.put(`/skus/${sku.id}`, {
        ...payload,
        clear_selection_version: selections(sku).length ? sku.selection_version : undefined,
      })
    } else await client.post('/skus', { ...payload, code: form.value.code.trim() })
    showForm.value = false
    ui.notify(sku && selections(sku).length ? '商品资料已更新，已取消采用旧版本' : sku ? '商品资料已更新' : '商品资料已保存')
    await list.reload(!editing.value)
  } catch (cause) {
    formError.value = errorMessage(cause, '保存失败，请检查商品编码。')
  } finally {
    busy.value = false
  }
}
async function remove(sku: Sku) {
  if (
    !(await ui.confirm(
      '删除商品资料',
      `将从商品列表中移除“${sku.name}”，已有任务记录会保留。`,
      '确认删除',
      true,
    ))
  )
    return
  try {
    await client.delete(`/skus/${sku.id}`)
    ui.notify('商品已移除')
    await list.reload(true)
  } catch (cause) {
    ui.notify(errorMessage(cause), 'error')
  }
}
function create(sku: Sku) {
  chosen.value = sku
  creation.value = true
}
</script>
<template>
  <PageHeading title="商品资料" description="新商品由录入人负责。企业管理员可分配给多位同事，每人都能独立完成创作与交付。">
    <button class="btn btn-primary" @click="open()">
      <AppIcon name="plus" :size="17" />
      录入新商品
    </button>
  </PageHeading>
  <div class="section-toolbar product-toolbar">
    <div class="filter-bar">
      <div class="search-input">
        <AppIcon name="search" :size="18" />
        <input
          v-model="query"
          type="search"
          placeholder="搜索名称或 SKU 编码"
          aria-label="搜索商品"
        />
      </div>
      <select v-model="category" class="select" aria-label="商品类目">
        <option value="">全部类目</option>
        <option>户外运动</option>
        <option>数码配件</option>
        <option>家居生活</option>
      </select>
        <label class="checkbox-label mine-filter"><input v-model="mine" type="checkbox" />我负责的</label>
    </div>
    <div class="row">
      <button v-if="!list.error" class="icon-button" title="刷新商品" aria-label="刷新" :disabled="list.loading" @click="list.reload()">
        <AppIcon name="refresh" :size="17" />
      </button>
      <div class="view-switch" role="group" aria-label="商品展示方式">
        <button class="icon-button" aria-label="卡片视图" title="卡片视图" :aria-pressed="!compact" @click="compact = false">
          <AppIcon name="grid" :size="17" />
        </button>
        <button class="icon-button" aria-label="列表视图" title="列表视图" :aria-pressed="compact" @click="compact = true">
          <AppIcon name="list" :size="19" />
        </button>
      </div>
    </div>
  </div>
  <PageState
    :loading="list.loading"
    :error="list.error"
    :error-code="list.errorCode"
    :empty="!list.items.length"
    :title="query || category || mine ? '没有匹配的商品' : '还没有商品资料'"
    :description="query || category || mine ? '更换或清除筛选条件，也可联系管理员分配商品。' : '录入名称、规格和参考图后，就能创建生成任务。'"
    icon="box"
    @retry="list.reload()"
  >
    <template v-if="query || category || mine" #action>
      <button class="btn btn-secondary" @click="resetFilters">清除筛选</button>
    </template>
    <div class="products-grid" :class="{ 'products-list': compact }">
      <article v-for="sku in list.items" :key="sku.id" class="product-card">
        <div class="product-cover">
          <MediaPreview :src="sku.images?.[0]" :alt="sku.name" :compact="compact" />
          <span class="category-tag">{{ sku.category || '未分类' }}</span>
        </div>
        <div class="product-info">
          <div class="product-meta">
            <h2 :title="sku.name">{{ sku.name }}</h2>
            <span class="code-pill">{{ sku.code }}</span>
            <span v-if="compact" class="subtle">{{ sku.category || '未分类' }}</span>
            <div class="product-team">
              <span class="owners" :title="sku.assignees?.map(accountName).join('、')">
                负责人 · {{ sku.assignees?.map(accountName).join('、') || '待分配' }}
              </span>
              <button v-if="user.userInfo?.role === 'admin'" class="text-button" :aria-label="'分配负责人 ' + sku.name" @click="assignment = sku">分配</button>
            </div>
            <div v-if="sku.latest_task" class="product-team">
              <div v-if="selections(sku).length" class="channel-choices">
                <span>已采用</span>
                <RouterLink v-for="[key, id] in selections(sku)" :key="key" class="text-button"
                  :aria-label="platformText(key) + ' 团队当前版本'" :to="'/workbench/' + id">{{ platformText(key) }}</RouterLink>
              </div>
              <RouterLink v-else class="text-button" :to="'/workbench/' + sku.latest_task.id">最近任务 <StatusBadge :status="sku.latest_task.status" /></RouterLink>
              <RouterLink v-if="sku.latest_task.total > 1" class="text-button" :to="{ path: '/tasks', query: { sku_id: sku.id } }">全部 {{ sku.latest_task.total }} 次</RouterLink>
            </div>
            <div v-else class="product-team no-tasks">尚未生成内容</div>
          </div>
          <p>{{ sku.description || '暂未填写商品描述' }}</p>
          <div class="product-specs">
            <span
              v-for="(value, key) in Object.fromEntries(
                Object.entries(sku.specs || {}).slice(0, 3),
              )"
              :key="key"
            >
              {{ key }}：{{ value }}
            </span>
            <span v-if="!Object.keys(sku.specs || {}).length">待补充商品规格</span>
          </div>
          <div v-if="user.canManage(sku)" class="product-actions">
            <button class="btn btn-sm product-create" @click="create(sku)">
              <AppIcon name="spark" :size="16" />
              生成内容
            </button>
            <button
              class="icon-button"
              :aria-label="`编辑${sku.name}`"
              title="编辑商品"
              @click="open(sku)"
            >
              <AppIcon name="edit" :size="17" />
            </button>
            <button
              class="icon-button"
              :aria-label="`删除${sku.name}`"
              title="删除商品"
              @click="remove(sku)"
            >
              <AppIcon name="trash" :size="17" />
            </button>
          </div>
          <div v-else class="product-actions subtle">仅可查看 · 联系管理员加入负责人</div>
        </div>
      </article>
    </div>
    <PaginationBar
      :page="list.page"
      :size="list.size"
      :total="list.total"
      :loading="list.loading"
      @change="list.page = $event"
    />
  </PageState>
  <AppDialog
    v-model="showForm"
    :title="editing ? '编辑商品资料' : '录入新商品'"
    description="填写商品名称、编码和类目，补充描述、规格或参考图。"
    :busy="busy || extracting"
    wide
  >
    <form id="sku-form" @submit.prevent="save">
      <div class="form-grid">
        <div class="field">
          <label for="sku-code">商品编码</label>
          <div class="row">
            <input
              :autofocus="!editing"
              id="sku-code"
              v-model="form.code"
              required
              maxlength="64"
              class="input"
              placeholder="例如 OUT-2026-001"
              :disabled="!!editing || busy"
            />
            <button
              v-if="!editing"
              type="button"
              class="btn btn-secondary btn-sm"
              @click="generateCode"
            >
              生成
            </button>
          </div>
        </div>
        <div class="field">
          <label for="sku-category">商品类目</label>
          <select id="sku-category" v-model="form.category" class="select" :disabled="busy">
            <option>户外运动</option>
            <option>数码配件</option>
            <option>家居生活</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label for="sku-name">商品名称</label>
        <input
          id="sku-name"
          :autofocus="!!editing"
          v-model="form.name"
          required
          class="input"
          maxlength="256"
          placeholder="填写实际商品名称"
          :disabled="busy"
        />
      </div>
      <div class="field">
        <div class="hint-label">
          <label for="sku-description">商品描述</label>
          <button class="text-button" type="button" :disabled="extracting || busy" @click="extract">
            <span v-if="extracting" class="spinner" />
            <AppIcon v-else name="spark" :size="16" />
            {{ extracting ? '正在提取…' : 'AI 提取规格' }}
          </button>
        </div>
        <textarea
          id="sku-description"
          v-model="form.description"
          maxlength="1024"
          class="textarea"
          placeholder="描述材质、尺寸、功能和实际卖点。"
          :disabled="busy || extracting"
        />
      </div>
      <div class="form-section">
        <div class="hint-label">
          <span class="field-label">商品规格</span>
          <button type="button" class="text-button" @click="addTemplates">添加类目空白字段</button>
        </div>
        <p>可以添加类目常用字段，再填入已确认的参数。</p>
        <div v-for="(spec, index) in specs" :key="index" class="spec-row">
          <input
            v-model="spec.key"
            class="input"
            placeholder="规格名称"
            :aria-label="`规格名称 ${index + 1}`"
            :disabled="busy || extracting"
          />
          <input
            v-model="spec.value"
            class="input"
            placeholder="真实数值"
            :aria-label="`规格数值 ${index + 1}`"
            :disabled="busy || extracting"
          />
          <button
            class="icon-button"
            type="button"
            :aria-label="`删除规格 ${index + 1}`"
            :disabled="busy || extracting"
            @click="specs.splice(index, 1)"
          >
            <AppIcon name="close" :size="16" />
          </button>
        </div>
        <button
          class="text-button spaced"
          type="button"
          :disabled="busy || extracting"
          @click="specs.push({ key: '', value: '' })"
        >
          <AppIcon name="plus" :size="15" />
          添加规格
        </button>
      </div>
      <div class="field">
        <label for="sku-images">参考图片地址（可选）</label>
        <textarea
          id="sku-images"
          v-model="form.images"
          class="textarea"
          placeholder="每行一个图片 URL，没有参考图时可留空。"
          :disabled="busy"
        />
        <small class="field-help">不会为你的商品自动填入其他产品的示例图片。</small>
      </div>
      <p class="cost-note">
        <AppIcon name="info" :size="16" />
        仅点击「AI 提取规格」并确认后才调用模型。直接保存商品不会产生模型费用。
      </p>
      <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy || extracting" @click="showForm = false">
        取消
      </button>
      <button class="btn btn-primary" type="submit" form="sku-form" :disabled="busy || extracting">
        <span v-if="busy" class="spinner" />
        {{ busy ? '正在保存…' : '保存商品' }}
      </button>
    </template>
  </AppDialog>
  <AssignProductDialog v-if="assignment" :product="assignment" @close="assignment = undefined"
    @saved="assignment = undefined; list.reload()" />
  <TaskCreateDialog
    v-if="creation"
    v-model="creation"
    :sku="chosen"
    @created="router.push(`/workbench/${$event}`)"
  />
</template>
<style scoped>
.channel-choices { display: flex; gap: 0 9px; flex-wrap: wrap; align-items: center; }
.product-team { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0 8px; width: 100%; font-size: 13px; color: var(--text-muted); }
.owners { flex: 1; min-width: 0; white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.product-team .text-button { font-size: 13px; min-height: 30px; }
.no-tasks { min-height: 30px; }
.mine-filter { white-space: nowrap; min-height: 40px; }
@media (max-width: 767px) { .product-team .text-button, .mine-filter { min-height: 44px; } }
</style>
