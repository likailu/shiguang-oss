<script setup lang="ts">
import { ref } from 'vue'
import { useHub } from '../store'
import { day } from '../data/utils'
import { download } from '../data/files'
import { request } from '../data/repository'
const props = defineProps<{ params: URLSearchParams; ids?: string[]; disabled?: boolean }>()
const hub = useHub(),
  busy = ref(false)
async function run(ev: Event) {
  const el = ev.target as HTMLSelectElement,
    format = el.value
  el.value = ''
  if (!format || props.ids?.length === 0) return
  const params = new URLSearchParams(props.params)
  params.set('export', format)
  busy.value = true
  try {
    const res = await request('export?' + params, {
      method: 'POST',
      body: JSON.stringify(props.ids ?? null),
      headers: { 'Content-Type': 'application/json' },
    })
    download(await res.blob(), '拾光记录-' + day() + '.' + format)
  } catch (e) {
    hub.toast((e as Error).message)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <select
    aria-label="导出记录"
    class="export"
    :disabled="busy || disabled || ids?.length === 0"
    @change="run"
  >
    <option disabled value="" selected>{{ busy ? '导出中…' : ids ? '导出所选' : '导出结果' }}</option>
    <option value="xlsx">Excel</option>
    <option value="csv">CSV</option>
    <option value="md">Markdown</option>
  </select>
</template>
<style scoped>
.export {
  font: inherit;
  font-size: 14px;
  color: inherit;
  min-width: 0;
  width: auto;
  cursor: pointer;
  padding: 5px 7px;
}
</style>
