<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ text: string; terms?: string[] }>()
const parts = computed(() => {
  const terms = (props.terms ?? [])
    .filter(Boolean)
    .slice()
    .sort((a, b) => b.length - a.length)
  if (!terms.length) return [props.text]
  const pattern = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')
  return props.text.split(new RegExp('(' + pattern + ')', 'ig'))
})
</script>
<template>
  <template v-for="(part, i) in parts" :key="i"
    ><mark v-if="i % 2">{{ part }}</mark
    ><template v-else>{{ part }}</template></template
  >
</template>
<style scoped>
mark {
  color: inherit;
  background: light-dark(#ffe8ae, #685222);
  border-radius: 3px;
}
</style>
