<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import client from '@/api/client'
import { useUiStore } from '@/stores/ui'
import { dateText, errorMessage } from '@/utils/format'
import type { ApiResponse, Member } from '@/types'
import AppDialog from './AppDialog.vue'
import AppIcon from './AppIcon.vue'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{ members: Member[]; admin: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const ui = useUiStore()
const labels = { invite: '邀请成员', disable: '停用成员', enable: '启用成员', renew: '重新邀请', revoke: '撤回邀请' }
const action = ref<keyof typeof labels>('invite')
const target = ref<Member>()
const name = ref(''), email = ref(''), successor = ref(''), query = ref('')
const open = ref(false), busy = ref(false), error = ref('')
const invitation = ref<{ code: string; expires_at: string }>()
const active = computed(() => props.members.filter(m => m.status === 'active'))
const filtered = computed(() => props.members.filter(m =>
  [m.name, m.email].some(value => value?.toLowerCase().includes(query.value.trim().toLowerCase())),
))
const transfer = computed(() => action.value === 'disable' && !!target.value?.products)
const statuses = { active: '在职', disabled: '已停用', invited: '待加入' }
watch(open, value => { if (!value) invitation.value = undefined })
function start(kind: keyof typeof labels, member?: Member) {
  action.value = kind
  target.value = member
  error.value = successor.value = ''
  name.value = member?.name || ''
  email.value = member?.email || ''
  open.value = true
}
async function save() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const base = '/workspace/members'
    type Result = ApiResponse<{ code?: string; expires_at?: string; transferred?: number }>
    const response = action.value === 'invite'
      ? await client.post<Result>(base, { name: name.value.trim(), email: email.value.trim() })
      : await client.patch<Result>(base + '/' + target.value!.id, {
          action: action.value, successor_id: transfer.value ? successor.value : undefined,
        })
    const result = response.data.data
    if (result.code && result.expires_at) {
      invitation.value = { code: result.code, expires_at: result.expires_at }
    } else {
      open.value = false
      ui.notify(result.transferred ? `已停用账号并交接 ${result.transferred} 件商品` : '成员状态已更新')
    }
    emit('changed')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="panel team-panel mb-5" aria-label="企业成员">
    <header class="team-head">
      <div>
        <h2>企业成员 <span>{{ active.length }} 人在职</span></h2>
        <p class="subtle">每位负责人都能独立完成商品录入、生成、审核和交付。每人可配置自己的模型，管理员还可分配商品和管理企业默认模型。</p>
      </div>
      <button v-if="admin" class="btn btn-primary" @click="start('invite')"><AppIcon name="plus" :size="16" />邀请成员</button>
    </header>
    <input v-if="members.length > 6" v-model="query" class="input" type="search" aria-label="搜索成员" placeholder="搜索成员" />
    <article v-for="member in filtered" :key="member.id" class="member-row">
      <div class="identity">
        <span class="initial" aria-hidden="true">{{ member.name.slice(0, 1) }}</span>
        <div><strong>{{ member.name }}</strong><p v-if="member.email" class="subtle">{{ member.email }}</p></div>
      </div>
      <span>{{ member.role === 'admin' ? '企业管理员' : '成员' }}</span>
      <span class="subtle">负责 {{ member.products }} 件商品</span>
      <StatusBadge :status="member.status === 'invited' ? 'pending' : member.status"
        :label="member.expires_at && Date.parse(member.expires_at) <= Date.now() ? '邀请已过期' : statuses[member.status]" />
      <div v-if="admin && member.role !== 'admin'" class="controls">
        <template v-if="member.status === 'invited'">
          <button class="text-button" @click="start('renew', member)">重新邀请</button>
          <button class="text-button" @click="start('revoke', member)">撤回</button>
        </template>
        <button v-else-if="member.status === 'active'" class="text-button" @click="start('disable', member)">停用</button>
        <button v-else class="text-button" @click="start('enable', member)">启用</button>
      </div>
    </article>
    <p v-if="!filtered.length" class="subtle mt-4">{{ query ? '没有匹配的成员。' : '暂无成员信息。' }}</p>
  </section>
  <AppDialog v-model="open" :busy="busy" :title="invitation ? '一次性邀请码' : labels[action]">
    <section v-if="invitation" class="invitation">
      <p>请私下将邀请码转交给 <strong>{{ name }}</strong>。对方在登录页选择「使用邀请码加入」，用 {{ email }} 设置自己的密码。</p>
      <code>{{ invitation.code }}</code>
      <p class="field-hint">有效至 {{ dateText(invitation.expires_at) }}。关闭后不再显示，如需新码请重新邀请。系统不会自动发送邮件。</p>
      <button class="btn btn-primary mt-4" @click="ui.copy(invitation.code)">复制邀请码</button>
    </section>
    <form v-else id="member-form" @submit.prevent="save">
      <template v-if="action === 'invite'">
        <div class="field"><label for="member-name">成员姓名</label><input id="member-name" v-model="name" class="input" maxlength="64" required /></div>
        <div class="field"><label for="member-email">工作邮箱</label><input id="member-email" v-model="email" type="email" class="input" maxlength="128" required /></div>
        <p class="field-hint">生成 48 小时内有效的一次性邀请码，请你转交给本人。</p>
      </template>
      <template v-else>
        <p><strong>{{ name }}</strong> · {{ email }}</p>
        <p v-if="action === 'disable'" class="mt-3">停用后该成员将无法访问工作空间，历史任务、素材和费用记录保留。</p>
        <p v-if="action === 'enable'" class="mt-3">该账号可以重新登录。已交接的商品不会自动转回。</p>
        <p v-if="action === 'renew' || action === 'revoke'" class="mt-3">原邀请码将立即失效。</p>
        <div v-if="transfer" class="field mt-4">
          <label for="successor">将 {{ target?.products }} 件商品交接给</label>
          <select id="successor" v-model="successor" class="select" required>
            <option value="" disabled>请选择在职成员</option>
            <option v-for="m in active.filter(m => m.id !== target?.id)" :key="m.id" :value="m.id">{{ m.name }} · {{ m.email }}</option>
          </select>
          <p class="field-hint">商品的其他负责人保持不变。</p>
        </div>
      </template>
      <p v-if="error" role="alert" class="form-error">{{ error }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy" @click="open = false">{{ invitation ? '完成' : '取消' }}</button>
      <button v-if="!invitation" form="member-form" type="submit" class="btn btn-primary"
        :disabled="busy || (transfer && !successor)">{{ action === 'invite' ? '生成邀请码' : transfer ? '交接并停用' : '确认' + labels[action] }}</button>
    </template>
  </AppDialog>
</template>

<style scoped>
.team-panel { padding: 0 22px; }
.team-head, .identity, .controls { display: flex; align-items: center; gap: 12px; }
.team-head { padding: 20px 0; justify-content: space-between; flex-wrap: wrap; }
.team-head h2 { font-size: 17px; margin-bottom: 6px; }
.team-head h2 span { margin-left: 8px; font-size: 12px; color: var(--primary); font-weight: 500; }
.member-row { display: grid; grid-template-columns: minmax(160px, 2fr) 100px 140px 105px 120px; align-items: center; gap: 12px; padding: 16px 0; border-top: 1px solid var(--border); }
.identity, .identity div, .member-row > * { min-width: 0; overflow-wrap: anywhere; }
.initial { flex: none; width: 38px; line-height: 38px; text-align: center; color: var(--primary); background: var(--primary-light); border-radius: 12px; font-weight: 700; }
.controls { justify-content: flex-end; }
.controls button { min-height: 44px; }
.member-row .status-badge { justify-self: start; }
.invitation { overflow-wrap: anywhere; }
.invitation code { display: block; margin: 16px 0; background: var(--surface-blue); padding: 14px; color: var(--primary-hover); border-radius: 8px; user-select: all; }
@media (max-width: 1120px) {
  .member-row { grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; }
  .member-row .status-badge { justify-self: end; }
  .controls { grid-column: span 2; }
  .team-panel { padding: 0 16px; }
}
</style>
