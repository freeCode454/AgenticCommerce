<script setup lang="ts">
import { ref } from 'vue'
import { dateText, safeUrl } from '@/utils/format'
import type { Asset } from '@/types'
import AppDialog from './AppDialog.vue'
import AppIcon from './AppIcon.vue'
import MediaPreview from './MediaPreview.vue'
import ArchiveDownload from './ArchiveDownload.vue'
import { archivePath } from '@/utils/archive'
import { assetKind as kind } from '@/utils/assetKind'

defineProps<{ selected: Asset }>()
defineEmits<{ close: [] }>()
const downloadFailure = ref('')
</script>
<template>
  <AppDialog :model-value="true" @update:model-value="$emit('close')" title="素材预览" wide>
    <div class="media-full">
      <MediaPreview
        :src="selected.url"
        :type="selected.type"
        :alt="selected.sku_name || '素材预览'"
        controls
      />
    </div>
    <dl class="details-list">
      <div>
        <dt>关联商品</dt>
        <dd>{{ selected.sku_name || '—' }}</dd>
      </div>
      <div>
        <dt>素材类型</dt>
        <dd>{{ kind(selected) }}</dd>
      </div>
      <div v-if="selected.create_time">
        <dt>生成时间</dt>
        <dd>{{ dateText(selected.create_time) }}</dd>
      </div>
      <div>
        <dt>素材 ID</dt>
        <dd>{{ selected.id }}</dd>
      </div>
    </dl>
    <p v-if="selected.is_mock" class="notice notice-warning mt-4">
      这是一条后端标记的示例素材，请核实后再用于交付。
    </p>
    <p v-if="selected.archive_status === 'pending'" class="notice mt-4">正在归档素材。</p>
    <p v-if="selected.archive_error" class="notice notice-warning mt-4">
      {{ selected.archive_error }}{{ selected.archive_status === 'retrying' ? '，系统会自动重试。' : '。' }}
    </p>
    <template #footer>
      <span v-if="downloadFailure" class="notice notice-danger" role="alert">{{ downloadFailure }}</span>
      <RouterLink
        v-if="selected.task_id && !['manual', 'manual_upload'].includes(selected.task_id)"
        class="btn btn-secondary"
        :to="`/workbench/${selected.task_id}`"
        @click="$emit('close')"
      >
        查看任务
      </RouterLink>
      <ArchiveDownload
        v-if="archivePath(selected.url)"
        :url="selected.url"
        class="btn btn-primary"
        @error="downloadFailure = $event"
      >
        下载原文件
      </ArchiveDownload>
      <a
        v-else-if="safeUrl(selected.url)"
        class="btn btn-primary"
        :href="safeUrl(selected.url)"
        target="_blank"
        rel="noopener noreferrer"
      >
        打开原文件
        <AppIcon name="external" :size="15" />
      </a>
    </template>
  </AppDialog>
</template>
