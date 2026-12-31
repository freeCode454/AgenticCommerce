<script setup lang="ts">
import { channels, findChannel, type Channel } from '@/config/channels'
const platform = defineModel<Channel>({ required: true })
defineProps<{ busy: boolean; review?: boolean }>()
</script>
<template>
  <div :class="{ 'form-grid': $slots.default }" class="channel-picker">
    <div class="field">
      <label>目标平台
        <select v-model="platform" class="select" aria-label="目标平台" :disabled="busy">
          <option v-for="item in channels" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
    </div>
    <slot />
    <p v-if="!review" class="channel-brief" aria-live="polite">
      {{ findChannel(platform)?.description }}。英文文案 · 3 张方图 · 视频请求 {{ findChannel(platform)?.video }}
    </p>
  </div>
</template>
<style scoped>
.field > label { display: grid; gap: 7px; min-width: 0; }
select { font-weight: 400; }
.channel-picker :deep(.field) { margin: 0; }
.channel-picker { row-gap: 10px; }
.channel-brief { grid-column: 1 / -1; margin: 0 0 12px; color: var(--text-muted); font-size: 13px; line-height: 1.7; }
.channel-picker:not(.form-grid) .channel-brief { margin-top: 8px; }
</style>
