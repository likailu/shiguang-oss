<script setup lang="ts">
import { computed, ref } from 'vue'
import { Copy } from 'lucide-vue-next'
import { copyFields } from '../data/copy'
const props = defineProps<{ text: string; label: string; fields?: Record<string, string> }>()
const extras = computed(() => copyFields(props.text, props.fields).slice(0, 100))
const status = ref('')
let seq = 0
async function copy(label: string, text: string) {
  const id = ++seq
  try {
    await navigator.clipboard.writeText(text)
    status.value = label + '已复制'
  } catch {
    status.value = '无法访问剪贴板，请选中文字手动复制'
  }
  window.setTimeout(() => {
    if (seq === id) status.value = ''
  }, 2600)
}
</script>
<template>
  <div v-if="text || extras.length" class="sg-flex quick">
    <button v-if="text" type="button" class="sg-link" @click="copy(label, text)">
      <Copy />复制{{ label }}
    </button>
    <button
      v-for="v in extras.slice(0, 5)"
      :key="v.text"
      type="button"
      class="sg-link"
      :title="v.text"
      @click="copy(v.label, v.text)"
    >
      复制{{ v.label
      }}<span v-if="extras.filter((x) => x.label === v.label).length > 1">
        · {{ v.text.slice(-6) }}</span
      >
    </button>
    <details v-if="extras.length > 5">
      <summary>更多字段</summary>
      <button
        v-for="v in extras.slice(5)"
        type="button"
        :key="v.text"
        class="sg-link"
        @click="copy(v.label, v.text)"
      >
        {{ v.label }} · {{ v.text }}
      </button>
    </details>
    <small v-if="status" role="status">{{ status }}</small>
  </div>
</template>
<style scoped>
.quick {
  flex-wrap: wrap;
  font-size: 13px;
  margin: 6px 0;
}
.quick button {
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  --ic: 14px;
}
</style>
