<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import client from '@/api/client'
import { useResource } from '@/composables/useResource'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'
import { errorMessage } from '@/utils/format'
import { modelTypes, suggestedModel, vendors } from '@/config/models'
import type { ApiResponse, EffectiveModel, Provider } from '@/types'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const user = useUserStore()
const ui = useUiStore()
const admin = computed(() => user.userInfo?.role === 'admin')
const company = ref(false)
const endpoint = (path = '') => '/providers' + path + (company.value ? '' : '?scope=personal')
const { data, loading, error, errorCode, reload } = useResource<{
  items: Provider[]
  effective?: EffectiveModel[]
}>(() => endpoint())
const open = ref(false)
const selected = ref<Provider | null>(null)
const busy = ref(false)
const failure = ref('')
const testing = ref('')
const locked = computed(() => busy.value || loading.value || !!testing.value)
const testResults = reactive<Record<string, string>>({})
const form = reactive({
  type: 'llm', service: 'dashscope', model: '', embedding_model: '', name: '', key: '',
  keyFrom: '', source: 'stored', replaceKey: false, isDefault: true,
})
const adding = computed(() => !selected.value)
const allowServer = computed(() => company.value && form.service === 'dashscope' && user.userInfo?.environment_credentials)
const existingKeys = computed(() => adding.value && !company.value
  ? data.value?.items.filter(p => p.key_status === 'encrypted' && service(p) === form.service) || [] : [])
const labels: Record<string, string> = {
  pending: '需重新保存', missing_key: '缺少密钥', invalid_config: '需更新配置',
}
const icons: Record<string, string> = { llm: 'spark', image: 'image', video: 'video' }
const config = (p: Provider) => p.effective_config || p.config || {}
const service = (p: Provider) => String(config(p).service || 'dashscope')
const vendor = (key?: string | null) => vendors[key || '']?.name || '未知厂商'

watch(admin, (allowed) => {
  if (!allowed && company.value) {
    company.value = false
    open.value = false
    void reload()
  }
})
function changeScope(shared: boolean) {
  if (locked.value || company.value === shared || (shared && !admin.value)) return
  company.value = shared
  void reload()
}
function setDefaults() {
  if (form.type !== 'llm') form.service = 'dashscope'
  form.model = suggestedModel(form.type, form.service)
  form.embedding_model = vendors[form.service].embedding
  form.source = 'stored'
  form.key = ''
  form.keyFrom = ''
  form.isDefault = !company.value || !data.value?.items.some(p => p.type === form.type && p.is_default)
}
function start(p?: Provider) {
  selected.value = p || null
  Object.assign(form, { type: p?.type || 'llm', service: p ? service(p) : 'dashscope',
    name: p?.name || '', replaceKey: false })
  setDefaults()
  if (p) {
    const cfg = config(p)
    form.model = String(cfg.model || form.model)
    form.embedding_model = String(cfg.embedding_model || form.embedding_model)
    form.isDefault = !!p.is_default
    if (allowServer.value && !(p.configuration_status === 'pending' && p.has_key))
      form.source = String(cfg.credential_source || 'stored')
  }
  failure.value = ''
  open.value = true
}
watch(open, (value) => {
  if (!value) {
    form.key = ''
    form.keyFrom = ''
    selected.value = null
  }
})
async function save() {
  if (busy.value || (company.value && !admin.value)) return
  const model = form.model.trim()
  if (!model || (form.type === 'llm' && !form.embedding_model.trim())) {
    failure.value = '请填写有效的模型 ID。'
    return
  }
  busy.value = true
  failure.value = ''
  try {
    const values = {
      name: form.name.trim() || model.slice(0, 64),
      config: {
        ...(adding.value ? { service: form.service } : {}),
        model, credential_source: form.source,
        ...(form.type === 'llm' ? { embedding_model: form.embedding_model.trim() } : {}),
      },
      is_default: form.isDefault ? 1 : 0,
    }
    if (selected.value) {
      await client.put(endpoint('/' + selected.value.id), {
        ...values,
        ...(form.replaceKey || form.key.trim() ? { api_key: form.key.trim() } : {}),
      })
      delete testResults[selected.value.id]
    } else {
      const key = form.keyFrom ? { key_from: form.keyFrom } : { api_key: form.key.trim() }
      await client.post(endpoint(), { ...values, type: form.type, ...(form.source === 'stored' ? key : {}) })
    }
    open.value = false
    ui.notify(form.isDefault
      ? company.value ? '已保存企业默认模型，成员的个人选择保持不变。' : '已选用该模型，后续新请求将使用你的密钥。'
      : '配置已保存为备用，可单独测试。')
    await reload()
  } catch (e) {
    failure.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}
async function toggle(p: Provider) {
  if (locked.value) return
  if (company.value && !(await ui.confirm('切换企业默认模型',
    '未设置个人模型的成员将在新请求中使用 ' + p.name + '。已提交的任务保持原配置。', '设为企业默认'))) return
  busy.value = true
  try {
    await client.put(endpoint('/' + p.id), { is_default: p.is_default ? 0 : 1 })
    ui.notify(p.is_default ? '已切回企业默认，请核对当前模型。' : '已切换' + modelTypes[p.type] + '模型。')
    await reload()
  } catch (e) {
    ui.notify(errorMessage(e), 'error')
  } finally {
    busy.value = false
  }
}
async function remove(p: Provider) {
  if (locked.value || company.value || !(await ui.confirm('删除个人模型',
    '将移除“' + p.name + '”及该配置保存的密钥。' + (p.is_default ? '后续请求将改用企业默认。' : '') +
    '已提交的任务和其他配置不受影响。', '删除模型', true))) return
  busy.value = true
  try {
    await client.delete(endpoint('/' + p.id))
    delete testResults[p.id]
    ui.notify('已删除个人模型。')
    await reload()
  } catch (e) {
    ui.notify(errorMessage(e), 'error')
  } finally {
    busy.value = false
  }
}
function refreshConfigurations() {
  for (const id of Object.keys(testResults)) delete testResults[id]
  void reload()
}
async function test(provider: Provider) {
  if (testing.value) return
  const withEmbedding = provider.type === 'llm' && service(provider) !== 'dashscope'
  if (
    !(await ui.confirm(
      '测试所选配置',
      withEmbedding
        ? '将用已保存的配置发送一条短文本和一条向量请求，可能产生费用。'
        : '将使用这条已保存配置的模型与凭据调用服务，可能产生费用。',
      '开始模型测试',
    ))
  )
    return
  testing.value = provider.id
  delete testResults[provider.id]
  try {
    const { data } = await client.post<
      ApiResponse<{
        status: string
        mode?: string
        latency_ms?: number | null
        model?: string
        embedding_model?: string
        embedding_dimensions?: number
      }>
    >(endpoint('/' + provider.id + '/test'), undefined, { timeout: 180_000 })
    const result = data.data
    testResults[provider.id] =
      result.status === 'success'
        ? `${result.mode === 'Mock' ? '配置测试返回 · 模拟模式（未验证真实服务）' : '配置测试通过 · 真实 API'}${result.model ? ` · ${result.model}` : ''}${result.latency_ms != null ? ` · ${result.latency_ms} ms` : ''}${result.embedding_dimensions ? ` · ${result.embedding_model} · ${result.embedding_dimensions} 维` : ''}`
        : '测试未通过，请检查此配置'
  } catch (e) {
    testResults[provider.id] = `测试失败：${errorMessage(e)}`
  } finally {
    testing.value = ''
  }
}
</script>
<template>
  <PageHeading title="模型服务" :description="company
    ? '企业默认供未单独选择模型的成员使用，调用费用由企业账号承担。'
    : '个人模型仅自己可用。未单独选择的用途沿用企业默认。'">
    <button class="btn btn-primary" :disabled="locked" @click="start()">
      <AppIcon name="plus" :size="17" /> 添加模型
    </button>
  </PageHeading>
  <div v-if="admin" class="model-scope" role="group" aria-label="配置范围">
    <button :aria-pressed="!company" :disabled="locked" @click="changeScope(false)">我的模型</button>
    <button :aria-pressed="company" :disabled="locked" @click="changeScope(true)">企业默认</button>
  </div>
  <PageState :loading="loading" :error="error" :error-code="errorCode" @retry="reload()">
    <section v-if="!company && data?.effective?.length" class="model-summary panel" aria-label="当前使用">
      <div v-for="item in data.effective" :key="item.type" class="model-item">
        <span class="provider-mark" :class="'provider-' + item.type">
          <AppIcon :name="icons[item.type]" :size="21" />
        </span>
        <div class="model-detail">
          <div class="model-label">{{ modelTypes[item.type] }}
            <span v-if="item.source !== 'none'" class="model-source" :class="{ mine: item.source === 'personal' }">
              {{ item.source === 'personal' ? '个人' : '企业默认' }}
            </span>
          </div>
          <strong>{{ item.model || '尚未配置' }}</strong>
          <p v-if="item.runtime_status !== 'ready'" class="model-warning">
            {{ item.source === 'none' ? '添加后即可选用' : labels[item.runtime_status] || '请检查配置' }}
          </p>
          <p v-else>{{ vendor(item.service) }}</p>
        </div>
      </div>
    </section>
    <section class="panel model-list">
      <header class="panel-heading">
        <h2>{{ company ? '企业模型' : '个人模型' }}</h2>
        <button class="model-action" aria-label="刷新配置" title="刷新配置" :disabled="locked" @click="refreshConfigurations">
          <AppIcon name="refresh" :size="17" />
        </button>
      </header>
      <div v-if="!data?.items.length" class="model-empty">
        <span class="provider-mark"><AppIcon name="spark" :size="23" /></span>
        <h3>{{ company ? '还没有企业模型' : '还没有个人模型' }}</h3>
        <p>{{ company ? '添加后设为企业默认，成员即可使用。' : '选择「添加模型」，填入自己的 API Key。' }}</p>
      </div>
      <article v-for="p in data?.items" :key="p.id" class="model-row">
        <div class="model-info">
          <span class="provider-mark" :class="'provider-' + p.type"><AppIcon :name="icons[p.type]" :size="19" /></span>
          <div class="model-detail">
            <div class="model-title">
              <h3>{{ p.name }}</h3>
              <span v-if="p.runtime_status !== 'ready'" class="model-warning">{{ labels[p.runtime_status || ''] || '请检查' }}</span>
              <span v-else-if="p.is_default" class="model-source mine">{{ company ? '企业默认' : '使用中' }}</span>
            </div>
            <p>{{ vendor(service(p)) }} · {{ modelTypes[p.type] }}<template v-if="config(p).model && config(p).model !== p.name"> · {{ config(p).model }}</template></p>
          </div>
        </div>
        <div class="model-actions">
          <button v-if="!p.is_default || !company" class="model-action model-use"
            :disabled="locked || (!p.is_default && p.runtime_status !== 'ready')" @click="toggle(p)">
            {{ p.is_default ? '用企业默认' : company ? '设为默认' : '使用' }}
          </button>
          <button class="model-action" aria-label="测试所选配置" :disabled="locked || p.runtime_status !== 'ready'" @click="test(p)">测试</button>
          <button class="model-action" aria-label="编辑配置" :disabled="locked" @click="start(p)">编辑</button>
          <button v-if="!company" class="model-action model-delete" aria-label="删除个人模型" title="删除个人模型" :disabled="locked" @click="remove(p)">
            <AppIcon name="trash" :size="17" />
          </button>
        </div>
        <p v-if="testResults[p.id]" role="status" class="provider-test-result">{{ testResults[p.id] }}</p>
        <p v-else-if="testing === p.id" role="status" class="provider-test-result">正在测试连接…</p>
      </article>
    </section>
    <p class="model-foot">保存和切换不会调用模型。测试和业务请求可能产生费用，已提交的任务继续使用原配置。</p>
  </PageState>
  <AppDialog v-model="open" :title="adding ? '添加模型' : '编辑模型配置'" :busy="busy"
    :description="company ? '企业配置 · 选为默认后供成员共用' : '个人配置 · 仅你可以使用和管理'">
    <form v-if="open" id="provider-edit" class="form-stack" @submit.prevent="save">
      <p v-if="failure" role="alert" class="form-error">{{ failure }}</p>
      <div class="model-selects">
        <div class="form-group">
          <label for="provider-type">用途</label>
          <select id="provider-type" v-model="form.type" class="select" :disabled="busy || !adding" @change="setDefaults">
            <option v-for="(label, key) in modelTypes" :key="key" :value="key">{{ label }}</option>
          </select>
        </div>
        <div class="form-group">
          <label for="provider-service">服务商</label>
          <select id="provider-service" v-model="form.service" class="select" :disabled="busy || !adding || form.type !== 'llm'" @change="setDefaults">
            <option v-for="(v, key) in vendors" :key="key" :value="key">{{ v.name }}</option>
          </select>
        </div>
      </div>
      <div class="form-group">
        <label for="provider-model">模型 ID</label>
        <input id="provider-model" v-model="form.model" class="input" required maxlength="128" :disabled="busy" autocapitalize="off" spellcheck="false" />
        <span v-if="form.type !== 'llm'" class="field-hint">图片和视频目前仅支持阿里云百炼。</span>
      </div>
      <div v-if="allowServer" class="form-group">
        <label for="provider-source">凭据来源</label>
        <select id="provider-source" v-model="form.source" class="select" :disabled="busy" @change="form.key = ''; form.replaceKey = false">
          <option value="stored">使用企业密钥</option>
          <option value="environment">使用服务端默认凭据</option>
        </select>
      </div>
      <div v-if="existingKeys.length" class="form-group">
        <label for="provider-existing">密钥来源</label>
        <select id="provider-existing" v-model="form.keyFrom" class="select" :disabled="busy" @change="form.key = ''">
          <option value="">输入新密钥</option>
          <option v-for="p in existingKeys" :key="p.id" :value="p.id">复用 {{ modelTypes[p.type] }} · {{ p.name }}</option>
        </select>
        <span v-if="form.keyFrom" class="field-hint">复制本人的同厂商密钥，之后可以分别更换。</span>
      </div>
      <label v-if="!adding && company && selected?.has_key" class="checkbox-label">
        <input v-model="form.replaceKey" type="checkbox" :disabled="busy" @change="form.key = ''" />替换或清空工作空间 API Key
      </label>
      <div v-if="!form.keyFrom && (form.replaceKey || (form.source === 'stored' && (!company || !selected?.has_key)))" class="form-group">
        <label for="provider-key">{{ adding ? 'API Key' : '新 API Key' }}</label>
        <input id="provider-key" v-model="form.key" class="input" type="password" autocomplete="new-password"
          :placeholder="selected?.has_key && !form.replaceKey ? '留空保留现有密钥' : '粘贴服务商提供的 API Key'"
          :required="adding || !selected?.has_key || selected?.key_status === 'unavailable'" :disabled="busy" />
        <p class="field-hint">{{ form.replaceKey ? '留空并保存将清除企业密钥。' : '密钥加密保存，不会再次显示。' }}</p>
      </div>
      <label class="checkbox-label">
        <input v-model="form.isDefault" type="checkbox" :disabled="busy" />
        {{ company ? '设为该类型默认配置' : '保存后用于我的新请求' }}
      </label>
      <details class="model-options">
        <summary>高级设置</summary>
        <div class="form-group">
          <label for="provider-name">配置名称</label>
          <input id="provider-name" v-model="form.name" class="input" :placeholder="form.model" maxlength="64" :disabled="busy" />
        </div>
        <div v-if="form.type === 'llm'" class="form-group">
          <label for="provider-embedding">向量模型 ID</label>
          <input id="provider-embedding" v-model="form.embedding_model" class="input" maxlength="128" :disabled="busy" />
          <p class="field-hint">知识库使用 1024 维向量。切换向量模型后，只会检索同模型建立的索引。</p>
        </div>
      </details>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy" @click="open = false">取消</button>
      <button type="submit" form="provider-edit" class="btn btn-primary" :disabled="busy">
        {{ busy ? '保存中…' : adding ? '添加模型' : '保存配置' }}
      </button>
    </template>
  </AppDialog>
</template>
<style scoped>
.model-scope { display: inline-flex; gap: 4px; padding: 4px; margin-bottom: 18px; background: #e9eff7; border-radius: 10px; }
.model-scope button, .model-action { min-height: 39px; padding: 0 18px; border-radius: 7px; color: var(--text-muted); font-weight: 550; }
.model-scope button[aria-pressed=true] { background: white; color: var(--primary-hover); box-shadow: 0 1px 4px #17233b16; }
.model-scope button:hover, .model-action:hover:not(:disabled) { color: var(--primary-hover); background: var(--surface-blue); }
.model-summary { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); margin-bottom: 20px; padding: 22px 0; }
.model-item, .model-info { display: flex; min-width: 0; gap: 14px; align-items: center; }
.model-item { padding: 2px 24px; align-items: flex-start; }
.model-item + .model-item { border-left: 1px solid var(--border); }
.model-detail { min-width: 0; overflow-wrap: anywhere; }
.model-detail p, .model-foot, .model-empty p { font-size: 13px; color: var(--text-muted); line-height: 1.65; }
.model-detail strong { display: block; margin: 7px 0 2px; font-size: 16px; font-weight: 600; }
.model-label, .model-title { display: flex; align-items: center; gap: 6px 10px; flex-wrap: wrap; }
.model-label { color: var(--text-muted); font-size: 13px; }
.model-source { background: #eff3f8; color: #4b5f77; padding: 2px 8px; border-radius: 5px; font-size: 12px; font-weight: 550; }
.model-source.mine { color: var(--primary-hover); background: var(--primary-light); }
.model-detail .model-warning { color: #99500b; font-size: 13px; }
.model-list .panel-heading { padding-block: 11px; }
.model-list h3 { font-weight: 600; font-size: 15px; margin: 0; overflow-wrap: anywhere; }
.model-empty, .model-row { border-top: 1px solid var(--border); }
.model-empty { display: grid; justify-items: center; gap: 9px; text-align: center; padding: 52px 22px; }
.model-empty .provider-mark { margin-bottom: 6px; }
.model-row { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 12px; padding: 18px 22px; align-items: center; }
.model-title { margin-bottom: 4px; }
.model-actions { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.model-action { display: inline-flex; align-items: center; justify-content: center; min-width: 40px; padding: 0 12px; }
.model-use { color: var(--primary-hover); background: var(--surface-blue); }
.model-delete:hover:not(:disabled) { color: #b52435; background: #fff0ef; }
.provider-test-result { grid-column: 1/-1; margin-top: 0; }
.model-foot { margin-top: 15px; }
.model-selects { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; }
.model-options { border-top: 1px solid var(--border); }
.model-options summary { color: var(--text-muted); cursor: pointer; padding: 14px 0 0; }
.model-options .form-group { margin-top: 14px; }
@media (max-width: 1180px) {
  .model-item { padding-inline: 15px; gap: 10px; }
  .model-item .provider-mark { width: 34px; height: 34px; }
}
@media (max-width: 760px) {
  .model-summary, .model-row { grid-template-columns: minmax(0,1fr); padding: 0 16px; }
  .model-item { padding: 14px 0; align-items: center; gap: 14px; }
  .model-item + .model-item { border-left: 0; border-top: 1px solid var(--border); }
  .model-item strong { margin: 3px 0 0; font-size: 15px; }
  .model-row { padding-block: 16px; }
  .model-action, .model-scope button { min-height: 44px; min-width: 44px; }
  .model-actions { justify-content: space-between; }
  .model-action { padding-inline: 9px; }
  .model-empty { padding: 32px 15px; }
}
@media (max-width: 440px) {
  .model-selects { grid-template-columns: minmax(0,1fr); }
}
</style>
