<script setup lang="ts">
import { ref } from 'vue'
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
function openJoin(create: boolean) {
  creating.value = create
  company.value = name.value = code.value = newPassword.value = failure.value = ''
  workEmail.value = email.value
  joining.value = true
}
async function joinCompany() {
  if (saving.value) return
  if (newPassword.value.trim().length < 12 || new TextEncoder().encode(newPassword.value).length > 72) {
    failure.value = '密码至少需要 12 个字符，且不能超过 72 字节。'
    return
  }
  failure.value = ''
  saving.value = true
  try {
    await client.post(creating.value ? '/workspace/register' : '/workspace/activate', {
      email: workEmail.value.trim(), password: newPassword.value,
      ...(creating.value ? { company: company.value.trim(), name: name.value.trim() } : { code: code.value.trim() }),
    })
    joining.value = false
    email.value = workEmail.value.trim()
    visible.value = false
    password.value = newPassword.value
    newPassword.value = code.value = ''
    ui.notify(creating.value ? '企业工作空间已创建' : '已加入企业工作空间')
    await login()
  } catch (cause) {
    failure.value = errorMessage(cause)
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
        <p class="login-subtitle">使用企业邮箱登录工作空间</p>
        <form @submit.prevent="login" :aria-busy="loading">
          <label for="login-email">工作邮箱</label>
          <div class="login-input">
            <AppIcon name="mail" :size="18" />
            <input
              id="login-email"
              v-model="email"
              type="email"
              required
              autocomplete="username"
              placeholder="you@company.com"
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
        </div>
      </div>
      <footer class="login-copyright">© {{ new Date().getFullYear() }} AgenticCommerce</footer>
    </section>
  </main>
  <AppDialog v-model="joining" :busy="saving" :title="creating ? '创建企业工作空间' : '加入企业工作空间'"
    :description="creating ? '你将成为企业管理员。新空间独立保存商品、成员和模型配置。' : '请使用收到邀请的工作邮箱。邀请码由企业管理员提供，48 小时内有效。'">
    <form id="workspace-access" @submit.prevent="joinCompany">
      <template v-if="creating">
        <div class="field"><label for="company">企业名称</label><input id="company" v-model="company" autocomplete="organization" maxlength="128" class="input" required /></div>
        <div class="field"><label for="personal-name">你的姓名</label><input id="personal-name" v-model="name" autocomplete="name" maxlength="64" class="input" required /></div>
      </template>
      <div class="field"><label for="work-email">企业邮箱</label><input id="work-email" v-model="workEmail" class="input" type="email" autocomplete="username" required maxlength="128" /></div>
      <div v-if="!creating" class="field"><label for="activation-code">邀请码</label><input id="activation-code" v-model="code" class="input" autocomplete="one-time-code" required maxlength="128" /></div>
      <div class="field"><label for="new-password">设置密码</label><input id="new-password" v-model="newPassword" class="input" type="password" required minlength="12" maxlength="72" autocomplete="new-password" />
        <p class="field-hint">至少 12 个字符，最多 72 字节。</p>
      </div>
      <p v-if="failure" role="alert" class="form-error">{{ failure }}</p>
    </form>
    <template #footer>
      <button class="btn btn-secondary" :disabled="saving" @click="joining = false">取消</button>
      <button class="btn btn-primary" type="submit" form="workspace-access" :disabled="saving">{{ creating ? '创建并登录' : '加入并登录' }}</button>
    </template>
  </AppDialog>
</template>
<style scoped>
.access-options { display: flex; justify-content: center; flex-wrap: wrap; gap: 0 22px; }
.access-options button { min-height: 44px; font-size: 13px; }
</style>
