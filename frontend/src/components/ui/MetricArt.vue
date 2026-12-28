<script setup lang="ts">
defineProps<{ name: string }>()
</script>
<template>
  <svg class="metric-art" :class="'art-' + name" viewBox="0 0 80 74" fill="none" aria-hidden="true">
    <g v-if="name === 'box'">
      <path fill="currentColor" opacity=".12" d="m5 53 29-13 40 13-32 17z" />
      <path fill="currentColor" opacity=".28" d="M11 22 40 8l29 14-29 15z" />
      <path fill="currentColor" opacity=".66" d="M11 22 40 37v29L11 51z" />
      <path fill="currentColor" d="M69 22 40 37v29l29-15z" />
      <path fill="white" opacity=".84" d="m22 16.5 8-3.8 29 14.5v11l-7 3.6V31.5z" />
      <path d="m17 45 10 5m-10-10 6 3" stroke="white" stroke-linecap="round" stroke-width="2.6"/>
    </g>
    <g v-else-if="name === 'layers'">
      <path v-for="(y, i) in [33, 21, 9]" :key="y" :transform="'translate(0 ' + y + ')'" d="M9 19q-3-2 0-4L37 1q3-1.5 6 0l28 14q3 2 0 4L43 34q-3 1.5-6 0z" fill="currentColor" :opacity="[.25,.55,.97][i]" />
      <path d="m30 27 7 4 13-8" fill="none" stroke="white" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <g v-else-if="name === 'image'">
      <rect x="23" y="11" width="47" height="45" rx="8" transform="rotate(10 46 33)" fill="currentColor" opacity=".25"/>
      <g transform="rotate(-9 35 39)">
        <rect x="10" y="18" width="51" height="44" rx="8" fill="#c0f2ea"/>
        <circle cx="25" cy="32" r="6" fill="white"/>
        <path fill="currentColor" opacity=".6" d="M10 51l12-9q3-2 6 0l27 20H18q-8 0-8-8z"/>
        <path fill="currentColor" d="M20 62l21-23q4-5 8-1l12 12v4q0 8-8 8z"/>
      </g>
    </g>
    <g v-else>
      <g transform="rotate(-8 40 39)">
        <path d="M12 29q0-7 7-8l35-7q6-1 6 5v18H12z" fill="currentColor" />
        <path d="m18 26 39-6v14H18z" fill="white" opacity=".9"/>
        <rect x="11" y="26" width="56" height="37" rx="7" fill="currentColor" />
        <path d="M11 32q0-6 6-6h44q6 0 6 6v10L11 57z" fill="white" opacity=".26"/>
        <rect x="47" y="37" width="23" height="15" rx="5" fill="#ffecd1" />
        <circle cx="55" cy="44.5" r="2.5" fill="currentColor"/>
      </g>
    </g>
  </svg>
</template>
