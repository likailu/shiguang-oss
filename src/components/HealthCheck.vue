<script setup lang="ts">
import { ref, watch } from 'vue'
import { get } from '../data/repository'
import { useHub } from '../store'
type Check = {
  revision: number
  files: number
  records: number
  issues: { kind: string; name: string }[]
}
const hub = useHub(),
  result = ref<Check>(),
  running = ref(false),
  issue = ref('')
watch(
  () => hub.data.revision,
  () => (result.value = undefined)
)
async function check() {
  running.value = true
  issue.value = ''
  result.value = undefined
  try {
    const data = await get<Check>('diagnostics')
    if (data.revision === hub.data.revision) result.value = data
    else issue.value = '数据已变化，请重新检查'
  } catch (e) {
    issue.value = (e as Error).message
  } finally {
    running.value = false
  }
}
</script>
<template>
  <div class="sg-flex mt-6">
    <h3 class="font-semibold sg-grow">数据健康</h3>
    <button class="sg-link" @click="check" :disabled="running">
      {{ running ? '正在检查…' : '运行检查' }}
    </button>
  </div>
  <p class="sg-note" aria-live="polite">
    {{
      issue ||
      (result
        ? '已核对 ' +
          result.records +
          ' 条记录和 ' +
          result.files +
          ' 个附件，' +
          (result.issues.length ? '发现 ' + result.issues.length + ' 个问题' : '未发现问题')
        : '检查 SQLite、搜索索引、原件和未引用文件。检查过程不会修改数据。')
    }}
  </p>
  <div class="sg-box" v-if="result?.issues.length">
    <div v-for="(item, i) in result.issues" :key="i" class="break-all">
      {{ item.kind }} · {{ item.name }}
    </div>
  </div>
</template>
