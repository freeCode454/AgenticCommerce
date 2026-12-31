<script setup lang="ts">
import { computed, ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { navigation } from '@/config/navigation'
import { accountName } from '@/utils/format'
import AppIcon from '@/components/ui/AppIcon.vue'
import BrandLogo from '@/components/ui/BrandLogo.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import UiHost from '@/components/ui/UiHost.vue'
const route = useRoute(),
  router = useRouter(),
  user = useUserStore()
const isLogin = computed(() => route.path === '/login')
const mobileOpen = ref(false),
  searchOpen = ref(false),
  query = ref(''),
  selected = ref(0)
const collapsed = ref(localStorage.getItem('ac-nav-collapsed') === '1')
const shortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'
function toggleSidebar() {
  collapsed.value = !collapsed.value
  localStorage.setItem('ac-nav-collapsed', collapsed.value ? '1' : '0')
}
const compact = ref(window.innerWidth < 1024),
  sidebar = ref<HTMLElement>(),
  accountMenu = ref<HTMLDetailsElement>()
let priorFocus: HTMLElement | null = null
function resize() {
  compact.value = window.innerWidth < 1024
  if (!compact.value) mobileOpen.value = false
}
const platform = computed(() => user.userInfo?.role === 'platform_admin')
const links = computed(() => user.userInfo
  ? navigation.filter((item) => !!item.platform === platform.value && (!item.admin || user.userInfo?.role === 'admin'))
  : [],
)
const groups = computed(() =>
  Array.from(new Set(links.value.map((item) => item.group))).map((title) => ({
    title,
    items: links.value.filter((item) => item.group === title && item.placement !== 'account'),
  })),
)
const accountLinks = computed(() => links.value.filter((item) => item.placement === 'account'))
const results = computed(() =>
  links.value.filter((item) => item.title.toLowerCase().includes(query.value.trim().toLowerCase())),
)
const displayName = computed(() => accountName(user.userInfo) || '已登录用户')
const initial = computed(() => displayName.value.slice(0, 1))
const roleLabel = computed(() =>
  platform.value ? '平台超级管理员' :
  user.userInfo?.role === 'admin' ? '企业管理员' : user.userInfo ? '成员' : '正在获取身份',
)
function retryIdentity() {
  window.location.reload()
}
function closeAccount(restoreFocus = false) {
  const focusedInside = accountMenu.value?.contains(document.activeElement)
  accountMenu.value?.removeAttribute('open')
  if (restoreFocus && focusedInside) accountMenu.value?.querySelector('summary')?.focus()
}
function outsideAccount(event: PointerEvent) {
  if (event.target instanceof Node && !accountMenu.value?.contains(event.target)) closeAccount()
}
function logout() {
  closeAccount()
  user.clearToken()
  void router.replace('/login')
}
function openSearch() {
  closeAccount(true)
  query.value = ''
  selected.value = 0
  searchOpen.value = true
}
function accountFocusOut(event: FocusEvent) {
  // focusout fires before the next element becomes document.activeElement.
  if (event.relatedTarget instanceof Node) {
    if (!accountMenu.value?.contains(event.relatedTarget)) closeAccount()
  } else {
    setTimeout(() => {
      if (!accountMenu.value?.contains(document.activeElement)) closeAccount()
    }, 0)
  }
}
function navigate(index: number) {
  const item = results.value[index]
  if (item) {
    searchOpen.value = false
    void router.push(item.path)
  }
}
function keydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !isLogin.value) {
    event.preventDefault()
    mobileOpen.value = false
    if (searchOpen.value) searchOpen.value = false
    else if (!document.querySelector('dialog[open]')) openSearch()
  }
  if (event.key === 'Escape') {
    mobileOpen.value = false
    if (accountMenu.value?.open) {
      closeAccount()
      accountMenu.value.querySelector('summary')?.focus()
    }
  }
  if (event.key === 'Tab' && mobileOpen.value) {
    const targets = Array.from(
      sidebar.value?.querySelectorAll<HTMLElement>('a,button:not(:disabled)') || [],
    )
    const first = targets[0],
      last = targets[targets.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last?.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first?.focus()
    }
  }
}
function moveSearch(delta: number) {
  if (results.value.length)
    selected.value = (selected.value + delta + results.value.length) % results.value.length
}
watch(query, () => (selected.value = 0))
watch(selected, async () => {
  await nextTick()
  document.querySelector('.command-selected')?.scrollIntoView({ block: 'nearest' })
})
watch(
  () => route.fullPath,
  () => {
    mobileOpen.value = false
    searchOpen.value = false
    closeAccount()
  },
)
watch(mobileOpen, async (value) => {
  document.body.classList.toggle('navigation-open', value)
  if (value) {
    priorFocus = document.activeElement as HTMLElement
    await nextTick()
    sidebar.value?.querySelector<HTMLElement>('a')?.focus()
  } else {
    await nextTick()
    if (priorFocus?.isConnected) priorFocus.focus()
  }
})
onMounted(() => {
  window.addEventListener('keydown', keydown)
  window.addEventListener('resize', resize)
  document.addEventListener('pointerdown', outsideAccount)
})
onUnmounted(() => {
  window.removeEventListener('keydown', keydown)
  window.removeEventListener('resize', resize)
  document.removeEventListener('pointerdown', outsideAccount)
  document.body.classList.remove('navigation-open')
})
</script>
<template>
  <RouterView v-if="isLogin" />
  <div v-else class="app-layout" :class="{ 'nav-collapsed': collapsed && !compact }">
    <a class="skip-link" href="#main-content">跳转到页面内容</a>
    <button
      v-if="mobileOpen"
      class="sidebar-overlay"
      tabindex="-1"
      aria-label="关闭导航"
      @click="mobileOpen = false"
    />
    <aside
      id="workspace-links"
      ref="sidebar"
      class="sidebar"
      :role="compact ? 'dialog' : undefined"
      :aria-modal="mobileOpen || undefined"
      :class="{ 'sidebar-open': mobileOpen }"
      :aria-label="platform ? '平台导航' : '工作空间导航'"
      :inert="compact && !mobileOpen"
    >
      <div class="brand-row">
        <BrandLogo :icon-only="collapsed && !compact" />
        <button v-if="compact" class="icon-button" aria-label="收起导航" @click="mobileOpen = false">
          <AppIcon name="close" />
        </button>
      </div>
      <nav class="sidebar-nav">
        <section v-for="group in groups" :key="group.title">
          <h2>{{ group.title }}</h2>
          <RouterLink
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :title="collapsed && !compact ? item.title : undefined"
            @click="mobileOpen = false"
            :class="{
              'nav-active':
                route.path === item.path ||
                (item.path === '/tasks' && route.path.startsWith('/workbench/')),
            }"
          >
            <AppIcon :name="item.icon" :size="18" />
            <span>{{ item.title }}</span>
          </RouterLink>
        </section>
      </nav>
    </aside>
    <div class="main-wrapper" :inert="compact && mobileOpen">
      <header class="app-header">
        <div class="breadcrumb">
          <button
            class="icon-button mobile-menu"
            aria-haspopup="dialog"
            aria-controls="workspace-links"
            aria-label="打开导航"
            :aria-expanded="mobileOpen"
            @click="mobileOpen = true"
          >
            <AppIcon name="menu" />
          </button>
          <button
            v-if="!compact"
            class="icon-button sidebar-toggle"
            :aria-expanded="!collapsed"
            :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
            :title="collapsed ? '展开侧栏' : '收起侧栏'"
            @click="toggleSidebar"
          >
            <AppIcon name="panel" :size="19" />
          </button>
          <span>{{ route.meta.group || '工作空间' }}</span>
          <AppIcon name="chevron-right" :size="13" />
          <strong>{{ route.meta.title }}</strong>
        </div>
        <div class="header-actions">
          <button class="search-trigger" aria-label="搜索功能页面" @click="openSearch">
            <AppIcon name="search" :size="17" />
            <span>搜索功能页面</span>
            <kbd>{{ shortcut }}</kbd>
          </button>
          <span class="header-divider" />
          <details ref="accountMenu" class="account-menu" @focusout="accountFocusOut">
            <summary aria-label="查看当前账号" :title="displayName">
              <span class="mini-avatar">{{ initial }}</span>
              <span class="header-user">
                <strong>{{ displayName }}</strong>
                <small>{{ roleLabel }}</small>
              </span>
              <AppIcon name="chevron-down" :size="14" />
            </summary>
            <div class="account-popover" role="group" aria-label="当前账号信息">
              <strong>{{ displayName }}</strong>
              <p>{{ user.userInfo?.email || '正在获取邮箱' }}</p>
              <p class="account-workspace">{{ user.userInfo?.tenant_name || '当前工作空间' }}</p>
              <RouterLink v-for="item in accountLinks" :key="item.path" :to="item.path" @click="closeAccount(true)">
                <AppIcon :name="item.icon" :size="16" />
                {{ item.title }}
              </RouterLink>
              <button @click="logout">
                <AppIcon name="logout" :size="16" />
                退出登录
              </button>
            </div>
          </details>
        </div>
      </header>
      <main id="main-content" class="page-content" tabindex="-1">
        <div v-if="user.identityError" class="notice notice-warning" role="alert">
          <AppIcon name="warning" />
          <span>无法获取当前身份：{{ user.identityError }}</span>
          <button class="text-button" @click="retryIdentity">重试</button>
        </div>
        <RouterView v-if="user.userInfo && !!route.meta.platform === platform" />
      </main>
    </div>
  </div>
  <AppDialog
    v-model="searchOpen"
    title="快速前往"
    description="搜索页面名称，使用方向键选择，按 Enter 打开。"
  >
    <div class="search-input">
      <AppIcon name="search" />
      <input
        v-model="query"
        autofocus
        role="combobox"
        :aria-expanded="!!results.length"
        aria-controls="page-results"
        :aria-activedescendant="results.length ? 'page-option-' + selected : undefined"
        aria-label="搜索功能页面"
        placeholder="你想前往哪里？"
        @keydown.down.prevent="moveSearch(1)"
        @keydown.up.prevent="moveSearch(-1)"
        @keydown.enter.prevent="navigate(selected)"
      />
    </div>
    <div id="page-results" class="command-results" role="listbox" aria-label="功能页面">
      <button
        v-for="(item, index) in results"
        :key="item.path"
        :id="'page-option-' + index"
        class="command-result"
        role="option"
        :aria-selected="selected === index"
        tabindex="-1"
        :class="{ 'command-selected': selected === index }"
        @click="navigate(index)"
      >
        <AppIcon :name="item.icon" />
        <span>{{ item.title }}</span>
        <small>{{ item.group }}</small>
        <AppIcon name="arrow-right" :size="16" />
      </button>
      <p v-if="!results.length" class="muted center padded">没有找到相关页面，请换个关键词。</p>
    </div>
  </AppDialog>
  <UiHost />
</template>
