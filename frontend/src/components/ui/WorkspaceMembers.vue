<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import client from '@/api/client'
import { useUiStore } from '@/stores/ui'
import { accountName, dateText, errorMessage } from '@/utils/format'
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
const inviteText = computed(() => invitation.value ? [
  '受邀邮箱：' + email.value,
  '邀请码：' + invitation.value.code,
  '在 AgenticCommerce 登录页选择「使用邀请码加入」，把这段信息粘贴到受邀邮箱栏，再设置自己的密码。请勿转发。',
].join('\n') : '')
const copyButton = ref<HTMLButtonElement>()
const copyStatus = ref('')
async function copyInvite() {
  const current = invitation.value
  if (!current) return
  try {
    await navigator.clipboard.writeText(inviteText.value)
    if (current === invitation.value) copyStatus.value = '已复制，请仅发给受邀人。'
  } catch {
    if (current === invitation.value) copyStatus.value = '未能自动复制，请手动选中上方邀请信息复制。'
  }
}
const active = computed(() => props.members.filter(m => m.status === 'active'))
const filtered = computed(() => props.members.filter(m =>
  [accountName(m), m.email].some(value => value?.toLowerCase().includes(query.value.trim().toLowerCase())),
))
const transfer = computed(() => action.value === 'disable' && !!target.value?.products)
const statuses = { active: '在职', disabled: '已停用', invited: '待加入' }
watch(open, value => {
  if (value) return
  invitation.value = target.value = undefined
  name.value = email.value = successor.value = error.value = copyStatus.value = ''
})
function start(kind: keyof typeof labels, member?: Member) {
  action.value = kind
  target.value = member
  error.value = successor.value = ''
  name.value = member?.name || ''
  email.value = member?.email || ''
  open.value = true
}
async function save() {
  if (busy.value || !props.admin || invitation.value) return
  email.value = email.value.trim().toLowerCase()
  if (action.value === 'invite') {
    const existing = props.members.find(m => m.email?.toLowerCase() === email.value)
    if (existing) {
      error.value = existing.status === 'invited' ? '该邮箱已有邀请，请在成员列表选择「重新邀请」。'
        : existing.status === 'disabled' ? '该账号已停用，请在成员列表选择「启用」。' : '该邮箱已加入本企业，可直接登录。'
      return
    }
  }
  busy.value = true
  error.value = ''
  try {
    const base = '/workspace/members'
    type Result = ApiResponse<{ code?: string; expires_at?: string; transferred?: number }>
    const response = action.value === 'invite'
      ? await client.post<Result>(base, { name: name.value.trim(), email: email.value })
      : await client.patch<Result>(base + '/' + target.value!.id, {
          action: action.value, successor_id: transfer.value ? successor.value : undefined,
        })
    const result = response.data.data
    if (action.value === 'invite' || action.value === 'renew') {
      if (!result.code || !result.expires_at) {
        error.value = '未收到完整邀请信息，请刷新成员列表后重新邀请。'
        emit('changed')
        return
      }
      invitation.value = { code: result.code, expires_at: result.expires_at }
      await nextTick()
      copyButton.value?.focus()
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
        <p class="subtle">同一商品可分配给多人，每位负责人都能独立完成生成、审核和交付。</p>
      </div>
      <button v-if="admin" class="btn btn-primary" @click="start('invite')"><AppIcon name="plus" :size="16" />邀请成员</button>
    </header>
    <input v-if="members.length > 6 || query" v-model="query" class="input" type="search" aria-label="搜索成员" placeholder="搜索成员" />
    <article v-for="member in filtered" :key="member.id" class="member-row">
      <div class="identity">
        <span class="initial" aria-hidden="true">{{ accountName(member).slice(0, 1) }}</span>
        <div><strong>{{ accountName(member) }}</strong><p v-if="member.email" class="subtle">{{ member.email }}</p></div>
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
  <AppDialog v-if="admin" v-model="open" :busy="busy" :title="invitation ? '一次性邀请码' : labels[action]">
    <section v-if="invitation" class="invitation" aria-live="polite">
      <p>请将以下信息私下发给 <strong>{{ name }}</strong>，系统不会自动发送邮件。</p>
      <div class="invite-message">{{ inviteText }}</div>
      <p class="field-hint">有效至 {{ dateText(invitation.expires_at) }}。关闭后无法再次查看，重新邀请会使原码失效。</p>
      <button ref="copyButton" class="btn btn-primary mt-4" @click="copyInvite">复制邀请信息</button>
      <p v-if="copyStatus" role="status" class="field-hint">{{ copyStatus }}</p>
    </section>
    <form v-else-if="open" id="member-form" @submit.prevent="save" @input="error = ''">
      <template v-if="action === 'invite'">
        <div class="field">
          <label for="member-name">成员姓名</label>
          <input id="member-name" v-model.trim="name" class="input" autocomplete="off" maxlength="64" pattern=".*\S.*" :disabled="busy" required />
        </div>
        <div class="field">
          <label for="member-email">受邀邮箱</label>
          <input id="member-email" v-model.trim="email" type="email" class="input" maxlength="128" pattern=".+@.+\..+"
            autocomplete="off" required aria-describedby="invite-help" placeholder="填写受邀成员本人的邮箱" :disabled="busy" />
          <p id="invite-help" class="field-hint">成员将用该邮箱登录，可用个人邮箱或公司邮箱。</p>
        </div>
        <p class="field-hint">邀请码 48 小时内有效。请将生成的邀请信息私下发给本人。</p>
      </template>
      <template v-else>
        <p><strong>{{ name }}</strong> · {{ email }}</p>
        <p v-if="action === 'disable'" class="mt-3">停用后该成员将无法访问工作空间，历史任务、素材和费用记录保留。</p>
        <p v-if="action === 'enable'" class="mt-3">该账号可以重新登录。已交接的商品不会自动转回。</p>
        <p v-if="action === 'renew' || action === 'revoke'" class="mt-3">原邀请码将立即失效。</p>
        <div v-if="transfer" class="field mt-4">
          <label for="successor">将 {{ target?.products }} 件商品交接给</label>
          <select id="successor" v-model="successor" class="select" :disabled="busy" required>
            <option value="" disabled>请选择在职成员</option>
            <option v-for="m in active.filter(m => m.id !== target?.id)" :key="m.id" :value="m.id">{{ accountName(m) }} · {{ m.email }}</option>
          </select>
          <p class="field-hint">商品的其他负责人保持不变。</p>
        </div>
      </template>
      <p v-if="error" role="alert" class="form-error">{{ error }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="busy" @click="open = false">{{ invitation ? '完成' : '取消' }}</button>
      <button v-if="!invitation" form="member-form" type="submit" class="btn btn-primary"
        :disabled="busy || (transfer && !successor)">{{ busy ? '正在提交…' : action === 'invite' ? '生成邀请码' : transfer ? '交接并停用' : '确认' + labels[action] }}</button>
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
.invitation, #member-form { overflow-wrap: anywhere; }
.invite-message { white-space: pre-wrap; margin: 16px 0; background: var(--surface-blue); padding: 14px; line-height: 1.9; border-radius: 8px; user-select: all; }
.invitation button { min-height: 44px; }
@media (max-width: 1120px) {
  .member-row { grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; }
  .member-row .status-badge { justify-self: end; }
  .controls { grid-column: span 2; }
  .team-panel { padding: 0 16px; }
}
</style>
