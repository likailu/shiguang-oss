<script setup lang="ts">
import { ref, watch } from 'vue'
import { get, send } from '../data/repository'
import { useHub } from '../store'
import { flowNames } from '../data/utils'
const props = defineProps<{ record?: string }>()
interface Change {
  revision: number
  title: string
  label: string
  at: string
  count: number
  contentOnly: boolean
  restore: boolean
  diffs: { field: string; old: unknown; new: unknown }[]
}
const hub = useHub(),
  open = ref(false),
  items = ref<Change[]>([]),
  loading = ref(false),
  error = ref(''),
  more = ref(false)
let generation = 0,
  revision = 0
function display(field: string, v: unknown) {
  if (v == null || v === '') return '—'
  if (field === '分类') return hub.data.categories.find((c) => c.id === v)?.name ?? String(v)
  if (field === '方向') return flowNames[v as keyof typeof flowNames] ?? String(v)
  if (Array.isArray(v)) return v.join('、') || '—'
  if (typeof v === 'object')
    return (
      Object.entries(v)
        .map(([k, text]) => k + '　' + text)
        .join('\n') || '—'
    )
  return String(v)
}
async function load(append = false) {
  const seq = ++generation
  if (!append) {
    items.value = []
    more.value = false
  }
  if (!open.value) return
  error.value = ''
  loading.value = true
  const p = new URLSearchParams()
  if (props.record) p.set('key', props.record)
  if (append) p.set('before', String(items.value.at(-1)?.revision))
  try {
    const result = await get<{ items: Change[]; revision: number }>('activity?' + p)
    if (seq !== generation) return
    revision = result.revision
    items.value.push(...result.items)
    more.value = result.items.length === 20
  } catch (e) {
    if (seq === generation) error.value = (e as Error).message
  } finally {
    if (seq === generation) loading.value = false
  }
}
watch([open, () => hub.data.revision, () => props.record], () => load())
async function replay(row: Change, restore = false) {
  if (
    !confirm(
      restore
        ? '还原这次修改之前的内容？现有附件、收藏和关联将保留。'
        : '撤销「' + row.label + '」？将同时处理涉及的 ' + row.count + ' 条记录。'
    )
  )
    return
  if (
    await hub.write(() =>
      send('activity/' + row.revision, 'POST', { revision, key: restore ? props.record : undefined })
    )
  ) {
    hub.toast(restore ? '已还原历史版本' : '操作已撤销')
  } else error.value = hub.message
}
</script>
<template>
  <details class="history mt-4" @toggle="open = ($event.target as HTMLDetailsElement).open">
    <summary>{{ record ? '版本历史' : '最近操作与撤销' }}</summary>
    <p class="sg-note" v-if="!record">展示本机的内容变更，展开后可撤销整次操作。恢复备份会清空历史。</p>
    <p class="sg-note" v-if="error" role="alert">{{ error }}</p>
    <small v-else-if="!items.length && !loading">还没有修改记录</small>
    <details v-for="row in items" :key="row.revision" class="sg-box mt-2">
      <summary>
        {{ row.label }} · {{ record ? '' : row.title + ' · '
        }}{{ new Date(row.at).toLocaleString('zh-CN') }}
        <small v-if="row.count > 1">涉及 {{ row.count }} 条</small>
      </summary>
      <small v-if="!record && row.count > 1"
        >这里展示第一条的变化，完整变更可在各自的版本历史查看。</small
      >
      <div v-for="d in row.diffs" :key="d.field" class="diff">
        <strong>{{ d.field }}</strong>
        <div>之前　{{ display(d.field, d.old) }}</div>
        <div>之后　{{ display(d.field, d.new) }}</div>
      </div>
      <div class="sg-flex flex-wrap mt-3">
        <small v-if="row.contentOnly"
          >此次更换过附件，历史仅保留原件名称。可在记录详情还原修改前的文字字段。</small
        >
        <button v-else class="sg-link" :disabled="hub.busy" @click="replay(row)">撤销这次操作</button>
        <button
          class="sg-link"
          v-if="record && row.restore"
          :disabled="hub.busy"
          @click="replay(row, true)"
        >
          还原修改前内容
        </button>
      </div>
    </details>
    <small v-if="loading">正在读取…</small
    ><button v-else-if="more" class="sg-link mt-2" @click="load(true)">更早的操作</button>
  </details>
</template>
<style scoped>
.history {
  font-size: 14px;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
}
.diff {
  margin-top: 10px;
  white-space: pre-wrap;
}
.diff div {
  max-height: 8em;
  overflow: auto;
}
.diff div:first-of-type {
  color: var(--sg-3);
}
</style>
