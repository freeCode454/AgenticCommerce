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
const route = useRoute(),
  router = useRouter(),
  user = useUserStore()
const email = ref(localStorage.getItem('remembered-email') || ''),
  password = ref(''),
  remember = ref(!!email.value),
  visible = ref(false),
  loading = ref(false),
  error = ref('')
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
        <p class="login-help">
          还没有访问权限？
          <strong>请联系你的企业管理员</strong>
        </p>
      </div>
      <footer class="login-copyright">© {{ new Date().getFullYear() }} AgenticCommerce</footer>
    </section>
  </main>
</template>
