<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import client from '@/api/client'
import { errorMessage, statusCode } from '@/utils/format'
import type { ApiResponse, UserInfo } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import BrandLogo from '@/components/ui/BrandLogo.vue'
import BrandScene from '@/components/ui/BrandScene.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
const route = useRoute(),
  router = useRouter(),
  user = useUserStore()
const email = ref(localStorage.getItem('remembered-email') || ''),
  password = ref(''),
  remember = ref(!!email.value),
  visible = ref(false),
  loading = ref(false),
  error = ref('')
const registration = useResource<{ enabled: boolean }>('/workspace/registration')
const ui = useUiStore()
const joining = ref(false), creating = ref(false), saving = ref(false)
const company = ref(''), name = ref(''), workEmail = ref(''), newPassword = ref(''), code = ref(''), failure = ref('')
const passwordTouched = ref(false), showNewPassword = ref(false)
const passwordIssue = computed(() => {
  if (Array.from(newPassword.value.trim()).length < 12) return '请设置至少 12 个字符的密码，首尾空格不计入长度。'
  if (new TextEncoder().encode(newPassword.value).length > 72) return '密码超过 72 字节，请减少字符。'
  return ''
})
watch(joining, (opened) => {
  if (opened) return
  company.value = name.value = workEmail.value = code.value = newPassword.value = failure.value = ''
  passwordTouched.value = showNewPassword.value = false
})
function openJoin(create: boolean) {
  creating.value = create
  // A remembered login may belong to the inviter or a different member.
  workEmail.value = ''
  visible.value = false
  password.value = ''
  joining.value = true
}
function pasteInvite(event: ClipboardEvent) {
  if (creating.value || saving.value) return
  const text = event.clipboardData?.getData('text/plain').trim()
  if (!text || !/[\r\n]/.test(text)) return
  event.preventDefault()
  const fields = text.match(/^受邀邮箱[：:]\s*([^\s@]+@[^\s@]+)\r?\n邀请码[：:]\s*([A-Za-z0-9_-]{1,128})(?:\r?\n|$)/)
  if (!fields || fields[1].length > 128) {
    workEmail.value = code.value = newPassword.value = ''
    failure.value = '无法识别邀请信息，请分别输入受邀邮箱和邀请码。'
    return
  }
  workEmail.value = fields[1]
  code.value = fields[2]
  failure.value = newPassword.value = ''
  passwordTouched.value = false
  document.getElementById('new-password')?.focus()
}
async function joinCompany() {
  if (saving.value) return
  passwordTouched.value = true
  if (passwordIssue.value) {
    document.getElementById('new-password')?.focus()
    return
  }
  failure.value = ''
  saving.value = true
  try {
    const account = workEmail.value.trim().toLowerCase()
    await client.post(creating.value ? '/workspace/register' : '/workspace/activate', {
      email: account, password: newPassword.value,
      ...(creating.value ? { company: company.value.trim(), name: name.value.trim() } : { code: code.value.trim() }),
    })
    if (account !== email.value.trim().toLowerCase()) remember.value = false
    email.value = account
    visible.value = false
    password.value = newPassword.value
    joining.value = false
    ui.notify(creating.value ? '企业工作空间已创建' : '已加入企业工作空间')
    await login()
    password.value = ''
    if (error.value) error.value = '账号已激活，自动登录未完成。请用刚设置的密码直接登录。'
  } catch (cause) {
    newPassword.value = ''
    passwordTouched.value = showNewPassword.value = false
    failure.value = !creating.value && statusCode(cause) === 400
      ? '请核对邀请中的邮箱和最新邀请码。已加入的成员可直接登录，邀请过期请联系企业管理员重新邀请。'
      : errorMessage(cause)
  } finally {
    saving.value = false
  }
}
async function login() {
  if (loading.value) return
  error.value = ''
  loading.value = true
  try {
    const response = await client.post<ApiResponse<{ access_token: string; user: UserInfo }>>(
      '/auth/login',
      { email: email.value.trim(), password: password.value },
    )
    if (!response.data.data.access_token) throw new Error('Missing access token')
    if (remember.value) localStorage.setItem('remembered-email', email.value.trim())
    else localStorage.removeItem('remembered-email')
    user.setToken(response.data.data.access_token)
    const target = typeof route.query.redirect === 'string' ? route.query.redirect : '/dashboard'
    const safe =
      target.startsWith('/') &&
      !target.startsWith('//') &&
      !target.startsWith('/login') &&
      router.resolve(target).matched.some((record) => record.path !== '/:pathMatch(.*)*')
    await router.replace(safe ? target : '/dashboard')
  } catch (cause) {
    error.value =
      statusCode(cause) === 401
        ? '邮箱或密码不正确，请核对后重试。'
        : errorMessage(cause, '登录未完成，请检查邮箱和密码后重试。')
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <main class="login-page">
    <section class="login-story">
      <BrandLogo />
      <div class="story-heading">
        <h1>从商品资料到<span>上架素材</span></h1>
        <p>用 AI 生成文案、图片和视频，集中完成审核与交付。</p>
      </div>
      <BrandScene />
    </section>
    <section class="login-form-side">
      <div class="login-form-wrap">
        <h2>欢迎回到创作现场</h2>
        <p class="login-subtitle">使用账号绑定的邮箱登录，首次加入企业请使用邀请码。</p>
        <form @submit.prevent="login" :aria-busy="loading">
          <label for="login-email">登录邮箱</label>
          <div class="login-input">
            <AppIcon name="mail" :size="18" />
            <input
              id="login-email"
              v-model.trim="email"
              type="email"
              required
              autocomplete="username"
              placeholder="请输入登录邮箱"
              maxlength="128"
              :disabled="loading"
              :aria-invalid="!!error"
              :aria-describedby="error ? 'login-error' : undefined"
              @input="error = ''"
              autofocus
            />
          </div>
          <label for="login-password">登录密码</label>
          <div class="login-input">
            <AppIcon name="lock" :size="18" />
            <input
              id="login-password"
              v-model="password"
              :type="visible ? 'text' : 'password'"
              required
              autocomplete="current-password"
              :aria-invalid="!!error"
              :aria-describedby="error ? 'login-error' : undefined"
              @input="error = ''"
              placeholder="输入你的密码"
              :disabled="loading"
            />
            <button
              type="button"
              class="icon-button"
              :aria-label="visible ? '隐藏密码' : '显示密码'"
              :aria-pressed="visible"
              @click="visible = !visible"
            >
              <AppIcon :name="visible ? 'eye-off' : 'eye'" :size="19" />
            </button>
          </div>
          <div class="login-options">
            <label class="checkbox-label">
              <input v-model="remember" type="checkbox" />
              记住邮箱
            </label>
          </div>
          <p v-if="error" id="login-error" class="form-error" role="alert">{{ error }}</p>
          <button class="btn btn-primary login-submit" type="submit" :disabled="loading">
            <span v-if="loading" class="spinner" />
            {{ loading ? '正在登录…' : '登录工作空间' }}
            <AppIcon v-if="!loading" name="arrow-right" :size="18" />
          </button>
        </form>
        <div class="login-help access-options">
          <button class="text-button" :disabled="loading" @click="openJoin(false)">使用邀请码加入</button>
          <button v-if="registration.data.value?.enabled" class="text-button" :disabled="loading" @click="openJoin(true)">创建企业工作空间</button>
          <button v-else-if="registration.error.value && registration.errorCode.value !== 403" class="text-button"
            :disabled="registration.loading.value || loading" @click="registration.reload()">重新检查注册入口</button>
        </div>
      </div>
      <footer class="login-copyright">© {{ new Date().getFullYear() }} AgenticCommerce</footer>
    </section>
  </main>
  <AppDialog v-model="joining" :busy="saving" :title="creating ? '创建企业工作空间' : '加入企业工作空间'"
    :description="creating ? '你将成为新工作空间的企业管理员。已有团队邀请时，请选择「使用邀请码加入」。' : '将管理员发来的完整邀请信息粘贴到受邀邮箱栏，或分别填写邮箱和邀请码。'">
    <form v-if="joining" id="workspace-access" @submit.prevent="joinCompany" @input="failure = ''">
      <template v-if="creating">
        <div class="field"><label for="company">企业名称</label>
          <input id="company" v-model.trim="company" autocomplete="organization" maxlength="128" class="input" pattern=".*\S.*" :disabled="saving" required />
        </div>
        <div class="field"><label for="personal-name">你的姓名</label>
          <input id="personal-name" v-model.trim="name" autocomplete="name" maxlength="64" class="input" pattern=".*\S.*" :disabled="saving" required />
        </div>
      </template>
      <div class="field">
        <label for="work-email">{{ creating ? '管理员登录邮箱' : '受邀邮箱' }}</label>
        <input id="work-email" v-model.trim="workEmail" class="input" type="email" :autocomplete="creating ? 'email' : 'off'"
          :placeholder="creating ? '输入你本人的常用邮箱' : '填写邀请中指定的邮箱'" required maxlength="128" pattern=".+@.+\..+"
          aria-describedby="work-email-hint" :disabled="saving" @paste="pasteInvite" />
        <p id="work-email-hint" class="field-hint">{{ creating
          ? '可用个人邮箱或公司邮箱，每个邮箱只能加入一家企业。'
          : '请填写管理员邀请你的邮箱，加入后用它登录。' }}</p>
      </div>
      <div v-if="!creating" class="field">
        <label for="activation-code">邀请码</label>
        <input id="activation-code" v-model.trim="code" class="input" autocomplete="one-time-code" autocapitalize="off"
          spellcheck="false" required maxlength="128" pattern=".*\S.*" aria-describedby="code-hint" :disabled="saving" @paste="pasteInvite" />
        <p id="code-hint" class="field-hint">邀请码仅可使用一次，48 小时内有效。请使用最新一次邀请。</p>
      </div>
      <div class="field">
        <label for="new-password">设置密码</label>
        <div class="password-field">
          <input id="new-password" v-model="newPassword" class="input" :type="showNewPassword ? 'text' : 'password'"
            required autocomplete="new-password" :disabled="saving" :aria-invalid="passwordTouched && !!passwordIssue"
            aria-describedby="password-help" @blur="passwordTouched = true" />
          <button type="button" class="icon-button" :aria-label="showNewPassword ? '隐藏新密码' : '显示新密码'"
            :aria-pressed="showNewPassword" :disabled="saving" @click="showNewPassword = !showNewPassword">
            <AppIcon :name="showNewPassword ? 'eye-off' : 'eye'" :size="19" />
          </button>
        </div>
        <p id="password-help" class="field-hint" :class="{ invalid: passwordTouched && passwordIssue }" aria-live="polite">
          {{ passwordTouched && passwordIssue ? passwordIssue : '至少 12 个字符，最多 72 字节。' }}
        </p>
      </div>
      <p v-if="failure" role="alert" class="form-error">{{ failure }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="saving" @click="joining = false">取消</button>
      <button class="btn btn-primary" type="submit" form="workspace-access" :disabled="saving">
        {{ saving ? '正在提交…' : creating ? '创建并登录' : '加入并登录' }}
      </button>
    </template>
  </AppDialog>
</template>
<style scoped>
.access-options { display: flex; justify-content: center; flex-wrap: wrap; gap: 0 22px; }
.access-options button { min-height: 44px; font-size: 13px; }
.password-field { position: relative; }
.password-field input { min-height: 44px; padding-right: 46px; }
.password-field button { position: absolute; right: 0; top: 0; width: 44px; height: 44px; }
.password-field input[aria-invalid=true] { border-color: var(--danger); }
.field-hint.invalid { color: var(--danger); }
</style>
