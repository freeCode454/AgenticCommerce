<script setup lang="ts">
import AppIcon from '@/components/ui/AppIcon.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import { useCollection } from '@/composables/useCollection'
import { dateText } from '@/utils/format'

interface Entry {
  id: string
  name: string
  company_id: string
  operator: string
  operator_id: string
  action: string
  reason: string
  created_at: string
}
const list = useCollection<Entry>('/platform/logs')
</script>
<template>
  <PageHeading title="操作记录" description="按时间倒序查看企业访问变更及其原因。">
    <button class="btn btn-secondary" :disabled="list.loading" @click="list.reload()">
      <AppIcon name="refresh" :size="16" />刷新
    </button>
  </PageHeading>
  <section class="card">
    <PageState :loading="list.loading" :error="list.error" :error-code="list.errorCode"
      :empty="!list.items.length" title="暂无操作记录" description="暂停或恢复企业访问后，记录会显示在这里。"
      @retry="list.reload()">
      <article v-for="entry in list.items" :key="entry.id" class="log-item">
        <header>
          <strong>{{ entry.action }} · {{ entry.name }}</strong>
          <time :datetime="entry.created_at">{{ dateText(entry.created_at) }}</time>
        </header>
        <p>{{ entry.reason }}</p>
        <footer>
          <span>企业编号 {{ entry.company_id }}</span>
          <span>操作人 {{ entry.operator }} · {{ entry.operator_id }}</span>
        </footer>
      </article>
    </PageState>
    <PaginationBar :page="list.page" :total="list.total" :size="list.size" :loading="list.loading"
      @change="list.page = $event" />
  </section>
</template>
<style scoped>
.log-item { overflow-wrap: anywhere; padding: 20px 0; }
.card :deep(.pagination) { padding-inline: 0; padding-bottom: 0; }
.log-item:first-child { padding-top: 0; }
.log-item + .log-item { border-top: 1px solid var(--border); }
header, footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px 20px; }
header strong { font-size: 16px; }
time, footer { color: var(--text-muted); font-size: 13px; }
p { margin: 12px 0; white-space: pre-wrap; }
</style>
