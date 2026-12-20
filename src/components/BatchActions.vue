<script setup lang="ts">
import { computed, ref } from 'vue'
import { useHub } from '../store'
import { get, send } from '../data/repository'
import { tokens } from '../data/utils'
import type { Entry } from '../data/types'
const props = defineProps<{
  params: URLSearchParams
  rows: Entry[]
  total: number
  revision?: number
  loading: boolean
}>()
const ids = defineModel<string[]>({ required: true })
const emit = defineEmits<{ done: [] }>()
const hub = useHub(),
  mode = ref('add'),
  labels = ref(''),
  category = ref(''),
  busy = ref(false)
const count = computed(() => ids.value.length)
const allPage = computed(() => props.rows.every((r) => ids.value.includes(r.id)))
function toggle() {
  const keys = props.rows.map((r) => r.id)
  ids.value = allPage.value
    ? ids.value.filter((k) => !keys.includes(k))
    : [...new Set([...ids.value, ...keys])]
}
async function all() {
  const url = props.params.toString()
  busy.value = true
  try {
    const data = await get<{ revision: number; ids: string[] }>('records?onlyKeys=true&' + url)
    if (url !== props.params.toString() || data.revision !== hub.data.revision) {
      hub.toast('筛选范围已变，请重新选择')
      return
    }
    ids.value = data.ids
  } catch (e) {
    hub.toast((e as Error).message)
  } finally {
    busy.value = false
  }
}
async function run() {
  const names = tokens(labels.value),
    action = mode.value
  if (action === 'category' && !category.value) return hub.toast('请先选择分类')
  if (['add', 'remove'].includes(action) && !names.length) return hub.toast('请先填写标签')
  if (!count.value || props.revision !== hub.data.revision) return hub.toast('请重新选择记录')
  const what =
    action === 'category'
      ? '移到「' + hub.category(category.value).name + '」'
      : action === 'trash'
        ? '移入回收站'
        : (action === 'add' ? '添加标签' : '移除标签') + '「' + names.join('、') + '」'
  if (!confirm('为选中的 ' + count.value + ' 条记录执行操作，' + what + '？')) return
  const body = {
    ids: ids.value,
    mode: action,
    labels: action === 'add' || action === 'remove' ? names : [],
    category: action === 'category' ? category.value : undefined,
  }
  if (await hub.write((revision) => send('batch', 'POST', { revision, ...body }))) {
    emit('done')
    hub.toast('批量操作已保存，可在数据管理中撤销')
  }
}
</script>
<template>
  <div class="sg-box multi">
    <div class="sg-flex flex-wrap">
      <strong class="sg-grow" aria-live="polite">已选 {{ count }} 条</strong>
      <button class="sg-link" @click="toggle" :disabled="loading || busy">
        {{ allPage ? '取消本页' : '全选本页' }}
      </button>
      <button class="sg-link" @click="all" v-if="total > rows.length" :disabled="loading || busy">
        全选 {{ total }} 条
      </button>
      <button class="sg-link" @click="ids = []" :disabled="!count || busy">清空选择</button>
    </div>
    <div class="sg-flex mt-3 flex-wrap">
      <select v-model="mode" aria-label="批量操作">
        <option value="add">添加标签</option>
        <option value="remove">移除标签</option>
        <option value="category">移动分类</option>
        <option value="trash">移入回收站</option>
      </select>
      <select class="sg-grow" v-if="mode === 'category'" aria-label="目标分类" v-model="category">
        <option value="">目标分类</option>
        <option v-for="c in hub.data.categories" :value="c.id" :key="c.id">{{ c.name }}</option>
      </select>
      <input
        v-else-if="mode !== 'trash'"
        class="sg-field sg-grow"
        v-model="labels"
        aria-label="批量标签"
        placeholder="用空格分隔标签"
      />
      <span v-else class="sg-grow" />
      <button
        class="sg-secondary"
        :class="{ 'sg-danger': mode === 'trash' }"
        :disabled="!count || loading || busy || hub.busy"
        @click="run"
      >
        确认操作
      </button>
    </div>
  </div>
</template>
<style scoped>
.multi {
  font-size: 14px;
}
.multi input,
.multi select {
  min-width: 0;
  max-width: 100%;
}
.multi input {
  width: 128px;
}
</style>
