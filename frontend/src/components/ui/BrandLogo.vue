<script setup lang="ts">
withDefaults(defineProps<{ light?: boolean; iconOnly?: boolean }>(), {
  light: false,
  iconOnly: false,
})
</script>
<template>
  <span class="brand" :class="{ 'brand-light': light }">
    <img src="/brand/logo-mark.svg" width="36" height="36" alt="AgenticCommerce 标志" />
    <strong v-if="!iconOnly">Agentic<span>Commerce</span></strong>
  </span>
</template>
