<script setup lang="ts">
import { ref, watch, nextTick, onMounted, onBeforeUnmount, onUpdated } from 'vue'
import AppIcon from './AppIcon.vue'
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    description?: string
    busy?: boolean
    detail?: string
    wide?: boolean
  }>(),
  { busy: false, wide: false },
)
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
const dialog = ref<HTMLDialogElement>()
const expanded = ref(false)
const dismiss = ref<HTMLButtonElement>()
const titleId = `dialog-${Math.random().toString(36).slice(2)}`
let previous: HTMLElement | null = null
let alive = true
let lastError = ''
onUpdated(() => {
  const alert = dialog.value?.querySelector<HTMLElement>('form [role="alert"]')
  const message = alert?.textContent || ''
  if (message && message !== lastError && dialog.value?.open) {
    alert?.scrollIntoView({ block: 'nearest' })
  }
  lastError = message
})
async function sync() {
  await nextTick()
  if (!alive || !dialog.value) return
  if (props.modelValue && !dialog.value.open) {
    lastError = ''
    expanded.value = false
    previous = document.activeElement as HTMLElement
    dialog.value.showModal()
    if (props.detail) dismiss.value?.focus({ preventScroll: true })
    dialog.value.scrollTop = 0
    const body = dialog.value.querySelector('.dialog-body')
    if (body) body.scrollTop = 0
  } else if (!props.modelValue && dialog.value.open) {
    dialog.value.close()
    if (previous?.isConnected) previous.focus()
  }
}
function close() {
  if (!props.busy) emit('update:modelValue', false)
}
function trap(event: KeyboardEvent) {
  if (event.key !== 'Tab' || !dialog.value) return
  const items = Array.from(
    dialog.value.querySelectorAll<HTMLElement>(
      'summary,button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])',
    ),
  ).filter((item) => item.tabIndex >= 0 && item.getClientRects().length && !item.closest('[inert]'))
  const first = items[0],
    last = items[items.length - 1]
  if (!first) {
    event.preventDefault()
    return
  }
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
function outside(event: MouseEvent) {
  // Keyboard activation of a child control can produce a click at (0, 0).
  // Only a pointer click on the dialog backdrop should be checked against its bounds.
  if (event.target !== dialog.value || event.detail === 0) return
  const rect = dialog.value?.getBoundingClientRect()
  if (
    rect &&
    (event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom)
  )
    close()
}
watch(() => props.modelValue, sync)
onMounted(sync)
onBeforeUnmount(() => {
  alive = false
  dialog.value?.close()
  if (previous?.isConnected) previous.focus()
})
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      :aria-describedby="description ? titleId + '-help' : undefined"
      class="app-dialog"
      :class="{ 'dialog-detail': detail, 'dialog-expanded': detail && expanded, 'dialog-wide': wide }"
      :aria-labelledby="titleId"
      :aria-busy="busy"
      @cancel.prevent="close"
      @keydown="trap"
      @click="outside"
    >
      <header class="dialog-heading">
        <span v-if="detail" class="detail-symbol"><AppIcon :name="detail" :size="22" /></span>
        <div class="dialog-caption">
          <slot name="eyebrow" />
          <h2 :id="titleId" :title="title">{{ title }}</h2>
          <p v-if="description" :id="titleId + '-help'">{{ description }}</p>
        </div>
        <slot name="heading-actions" />
        <button
          v-if="detail"
          type="button"
          class="icon-button detail-size"
          :aria-label="expanded ? '还原窗口' : '放大窗口'"
          :title="expanded ? '还原窗口' : '放大窗口'"
          @click="expanded = !expanded"
        >
          <AppIcon :name="expanded ? 'minimize' : 'maximize'" :size="18" />
        </button>
        <button
          ref="dismiss"
          type="button"
          class="icon-button"
          :disabled="busy"
          :aria-label="`关闭${title}`"
          @click="close"
        >
          <AppIcon name="close" />
        </button>
      </header>
      <slot name="toolbar" />
      <div class="dialog-body" :tabindex="detail ? 0 : undefined"><slot /></div>
      <footer v-if="$slots.footer" class="dialog-footer">
        <slot name="footer" />
      </footer>
    </dialog>
  </Teleport>
</template>
