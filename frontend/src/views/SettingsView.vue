<script setup lang="ts">
import { computed } from 'vue'
import { useResource } from '@/composables/useResource'
import { useUserStore } from '@/stores/user'
import { accountName } from '@/utils/format'
import type { Member, SystemStatus } from '@/types'
import WorkspaceMembers from '@/components/ui/WorkspaceMembers.vue'
import PageHeading from '@/components/ui/PageHeading.vue'
import PageState from '@/components/ui/PageState.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
const user = useUserStore()
const admin = computed(() => user.userInfo?.role === 'admin')
const { data, loading, error, errorCode, reload } = useResource<SystemStatus>('/system/status', admin.value)
const members = useResource<{ items: Member[] }>('/workspace/members')
function refresh() {
  if (members.error.value && members.errorCode.value !== 403) void members.reload()
  if (admin.value && errorCode.value !== 403) void reload()
}
const services = [
  {
    key: 'postgres',
    name: '业务数据库',
    icon: 'database',
    description: '保存商品、任务与内容记录。',
  },
  {
    key: 'redis',
    name: '任务与缓存',
    icon: 'layers',
    description: '支持任务执行与实时状态通信。',
  },
  {
    key: 'storage',
    name: '媒体存储',
    icon: 'image',
    description: '保存生成的图片与视频文件。',
  },
]
</script>
<template>
  <PageHeading
    title="工作空间设置"
    :description="admin ? '管理企业成员，查看当前账号和服务状态。' : '查看企业成员、当前工作空间和登录账号。'"
  >
    <button v-if="admin && !error && !members.error.value" class="btn btn-secondary" :disabled="loading" @click="reload()">
      <AppIcon name="refresh" :size="16" />
      检查服务状态
    </button>
  </PageHeading>
  <!-- Keep the one-time invitation dialog mounted if reloading the member list fails. -->
  <div v-if="members.data.value" v-show="!members.error.value">
    <WorkspaceMembers :members="members.data.value.items" :admin="admin" @changed="members.reload()" />
  </div>
  <PageState v-if="!members.data.value || members.error.value" :loading="members.loading.value"
    :error="members.error.value" :error-code="members.errorCode.value" :show-retry="!error || errorCode === 403" @retry="members.reload()" />
  <div class="two-grid mb-5">
    <section class="card">
      <h2 class="content-title mb-4">当前工作空间</h2>
      <dl class="details-list">
        <div>
          <dt>工作空间名称</dt>
          <dd>
            {{ data?.tenant_name || user.userInfo?.tenant_name || '暂不可用' }}
          </dd>
        </div>
        <div>
          <dt>工作空间 ID</dt>
          <dd>
            {{ data?.tenant_id || user.userInfo?.tenant_id || '暂不可用' }}
          </dd>
        </div>
      </dl>
      <p class="field-hint mt-4">所有内容与用量均以当前工作空间为范围。</p>
    </section>
    <section class="card">
      <h2 class="content-title mb-4">我的账号</h2>
      <dl class="details-list">
        <div>
          <dt>姓名</dt>
          <dd>{{ accountName(user.userInfo) || '暂不可用' }}</dd>
        </div>
        <div>
          <dt>登录邮箱</dt>
          <dd>{{ user.userInfo?.email || '暂不可用' }}</dd>
        </div>
        <div>
          <dt>角色</dt>
          <dd>
            {{ user.userInfo?.role === 'admin' ? '企业管理员' : user.userInfo ? '成员' : '暂不可用' }}
          </dd>
        </div>
      </dl>
    </section>
  </div>
  <div v-if="admin" class="section-heading">
    <div>
      <h2>服务状态</h2>
      <p>显示服务端最近一次实际检查结果。</p>
    </div>
  </div>
  <PageState v-if="admin" :loading="loading" :error="error" :error-code="errorCode" @retry="refresh">
    <div class="service-grid mb-5">
      <article v-for="service in services" :key="service.key" class="service-card">
        <AppIcon :name="service.icon" :size="24" />
        <h3>{{ service.name }}</h3>
        <StatusBadge
          :status="data?.dependencies[service.key] || 'unknown'"
          :label="data?.dependencies[service.key] ? '' : '未提供状态'"
        />
        <p>{{ service.description }}</p>
      </article>
    </div>
  </PageState>
</template>
