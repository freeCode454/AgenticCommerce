<script setup lang="ts">
import { computed, ref } from 'vue'
import client from '@/api/client'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { useCollection } from '@/composables/useCollection'
import { useUiStore } from '@/stores/ui'
import { dateText, errorMessage, statusCode } from '@/utils/format'

interface Company {
  id: string
  name: string
  status: 'active' | 'disabled'
  member_count: number
  created_at: string
  updated_at: string
  busy: boolean
}

const list = useCollection<Company>('/platform/companies')
const ui = useUiStore()
const search = ref('')
const status = ref('')
const selected = ref<Company>()
const open = ref(false)
const saving = ref(false)
const reason = ref('')
const failure = ref('')
const stale = ref(false)
const suspending = computed(() => selected.value?.status === 'active')
const action = computed(() => suspending.value ? '暂停访问' : '恢复访问')

function filter() {
  list.params.q = search.value.trim() || undefined
  list.params.status = status.value || undefined
  void list.reload(true)
}
function select(company: Company) {
  selected.value = company
  reason.value = failure.value = ''
  stale.value = false
  open.value = true
}
async function save() {
  const company = selected.value
  if (!company || saving.value || stale.value || reason.value.trim().length < 2) return
  saving.value = true
  failure.value = ''
  try {
    await client.patch('/platform/companies/' + encodeURIComponent(company.id), {
      action: suspending.value ? 'suspend' : 'resume',
      expected_updated_at: company.updated_at,
      reason: reason.value.trim(),
    })
    open.value = false
    ui.notify(suspending.value ? '已暂停企业访问，原有登录和邀请已失效。' : '企业访问已恢复，成员可重新登录。')
    await list.reload()
    if (list.page > 1 && !list.error && !list.items.length) list.page--
  } catch (error) {
    failure.value = errorMessage(error)
    if ([404, 409].includes(statusCode(error) || 0)) {
      stale.value = true
      void list.reload()
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <PageHeading title="企业管理" description="查看企业概况，管理工作空间访问。平台账号无法进入企业业务页面。">
    <button type="button" class="btn btn-secondary" :disabled="list.loading" @click="list.reload()">
      <AppIcon name="refresh" :size="16" />刷新
    </button>
  </PageHeading>
  <section class="card">
    <form class="company-filters" role="search" @submit.prevent="filter">
      <input v-model="search" type="search" class="input" placeholder="搜索企业名称或完整编号"
        aria-label="企业名称或编号" maxlength="128" @search="!search && filter()" />
      <select v-model="status" aria-label="访问状态" class="select" @change="filter">
        <option value="">全部状态</option>
        <option value="active">正常</option>
        <option value="disabled">已暂停</option>
      </select>
      <button class="btn btn-primary" type="submit" :disabled="list.loading"><AppIcon name="search" :size="16" />查询</button>
    </form>
    <PageState :loading="list.loading" :error="list.error" :error-code="list.errorCode"
      :empty="!list.items.length" title="暂无符合条件的企业" description="可调整查询条件，或在企业注册后刷新列表。"
      @retry="list.reload()">
      <div class="company-row company-head" aria-hidden="true">
        <span>企业名称 / 编号</span><span>在职成员</span><span>创建时间</span><span>访问状态</span><span>操作</span>
      </div>
      <article v-for="company in list.items" :key="company.id" class="company-row">
        <div class="company-name">
          <strong>{{ company.name }}</strong>
          <small :title="company.id">{{ company.id }}</small>
        </div>
        <span class="company-count">{{ company.member_count }} 人</span>
        <span class="company-time">{{ dateText(company.created_at) }}</span>
        <div class="company-state">
          <StatusBadge :status="company.status" :label="company.status === 'active' ? '正常' : '已暂停'" />
          <small v-if="company.busy">任务处理中</small>
        </div>
        <button class="btn btn-secondary" :disabled="company.busy && company.status === 'active'"
          @click="select(company)">{{ company.status === 'active' ? '暂停访问' : '恢复访问' }}</button>
      </article>
    </PageState>
    <PaginationBar :page="list.page" :total="list.total" :size="list.size" :loading="list.loading"
      @change="list.page = $event" />
  </section>
  <AppDialog v-model="open" :busy="saving" :title="action" :description="suspending
    ? '所有成员的现有登录和待用邀请将失效。企业数据会保留。'
    : '在职成员可重新登录。已停用的成员不会自动启用，失效邀请需重新发送。'">
    <form v-if="selected" id="access-form" @submit.prevent="save">
      <div class="company-name selected-company"><strong>{{ selected.name }}</strong><small>{{ selected.id }}</small></div>
      <div class="field">
        <label for="change-reason">操作原因</label>
        <textarea id="change-reason" v-model="reason" class="textarea" rows="3" minlength="2" maxlength="200"
          placeholder="填写 2–200 个字符，原因会写入平台操作记录" required :disabled="saving || stale" />
      </div>
      <p v-if="failure" class="form-error" role="alert">{{ failure }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="saving" @click="open = false">{{ stale ? '关闭' : '取消' }}</button>
      <button v-if="!stale" type="submit" form="access-form" class="btn" :class="suspending ? 'btn-danger' : 'btn-primary'"
        :disabled="saving || reason.trim().length < 2">{{ saving ? '正在提交…' : '确认' + action }}</button>
    </template>
  </AppDialog>
</template>

<style scoped>
.company-filters { display: grid; grid-template-columns: minmax(0, 1fr) 150px auto; gap: 12px; margin-bottom: 20px; }
.company-filters .input, .company-filters .select { min-width: 0; }
.company-row { display: grid; grid-template-columns: minmax(0, 1fr) 88px 150px 100px auto; align-items: center; gap: 16px; padding: 18px 0; border-bottom: 1px solid var(--border); }
.company-row:last-of-type { border-bottom: 0; }
.company-head { font-size: 13px; color: var(--text-muted); padding: 10px 0; }
.company-head span:last-child, .company-row .btn { width: 100px; text-align: center; }
.company-name, .company-state { display: grid; justify-items: start; gap: 5px; overflow-wrap: anywhere; min-width: 0; }
.company-name small, .company-state small, .company-time { color: var(--text-muted); font-size: 13px; }
.selected-company { padding: 14px; margin-bottom: 18px; border-radius: 10px; background: var(--primary-light); }
.company-name small { max-width: 100%; user-select: all; }
.card :deep(.pagination) { padding-inline: 0; padding-bottom: 0; }
@media (max-width: 950px), (min-width: 1024px) and (max-width: 1190px) {
  .company-head { display: none; }
  .company-row { grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
  .company-state { grid-column: 2; grid-row: 1; justify-items: end; }
  .company-count { grid-column: 1; }
  .company-count::before { content: '在职成员 '; }
  .company-time { grid-column: 1; }
  .company-time::before { content: '创建于 '; }
  .company-row .btn { grid-column: 2; grid-row: 2 / 4; }
}
@media (max-width: 580px) {
  .company-filters { grid-template-columns: minmax(0, 1fr) auto; gap: 8px; margin-bottom: 6px; }
  .company-filters input { grid-column: 1 / -1; }
  .company-row .company-name small { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
}
</style>
