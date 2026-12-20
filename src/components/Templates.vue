<script setup lang="ts">
import { computed, ref } from 'vue'
import { useHub } from '../store'
import type { RecordTemplate } from '../data/types'
import { uid, tokens } from '../data/utils'
const props = defineProps<{ pendingTags: string }>()
const emit = defineEmits<{ applied: [] }>()
const hub = useHub(),
  list = computed(() => hub.data.prefs.templates ?? []),
  row = computed(() => hub.editor!),
  selected = ref(''),
  message = ref('')
const current = computed(() => list.value.find((t) => t.id === selected.value))
async function save() {
  const name = prompt(
    '模板名称。保存标题、正文、分类、标签、金额类型和字段名，不带入金额、日期、字段值或附件。',
    current.value?.name ?? ''
  )?.trim()
  if (!name) return
  if (name.length > 80) {
    message.value = '模板名称最多 80 字'
    return
  }
  const prior = list.value.find((t) => t.name === name)
  if (prior && !confirm('同名模板已存在，覆盖它吗？')) return
  const r = row.value
  const next: RecordTemplate = {
    id: prior?.id ?? uid(),
    name,
    title: r.title,
    text: r.text,
    categoryId: r.categoryId,
    flow: r.flow ?? 'expense',
    tags: [...new Set([...r.tags, ...tokens(props.pendingTags)])],
    fields: Object.keys(r.metadata),
  }
  if (
    await hub.update((s) => (s.prefs.templates = [...list.value.filter((t) => t.id !== next.id), next]))
  ) {
    selected.value = next.id
    message.value = '已保存模板 · ' + name
  } else message.value = hub.message
}
function apply() {
  const t = current.value
  if (!t) return
  if (!hub.data.categories.some((c) => c.id === t.categoryId)) {
    message.value = '模板的分类已删除，请另存模板'
    return
  }
  if (
    (hub.dirty || row.value.title || row.value.text) &&
    !confirm('用模板替换标题、正文、分类、标签和金额类型？现有金额、日期、附件及自定义字段值会保留。')
  )
    return
  Object.assign(row.value, {
    title: t.title,
    text: t.text,
    categoryId: t.categoryId,
    tags: [...t.tags],
    flow: t.flow,
    metadata: { ...Object.fromEntries(t.fields.map((k) => [k, ''])), ...row.value.metadata },
  })
  emit('applied')
  message.value = '已应用 · ' + t.name
}
async function remove() {
  const t = current.value
  if (!t || !confirm('删除模板「' + t.name + '」？已保存的记录不受影响。')) return
  if (await hub.update((s) => (s.prefs.templates = list.value.filter((v) => v.id !== t.id)))) {
    selected.value = ''
    message.value = '模板已删除'
  } else message.value = hub.message
}
</script>
<template>
  <div class="sg-flex flex-wrap mt-3">
    <template v-if="list.length">
      <select v-model="selected" aria-label="记录模板" class="sg-grow min-w-0 max-w-full">
        <option value="">选择模板</option>
        <option v-for="t in list" :key="t.id" :value="t.id">{{ t.name }}</option>
      </select>
      <button type="button" v-if="selected" class="sg-link" @click="apply" :disabled="hub.busy">
        应用模板
      </button>
      <button
        type="button"
        v-if="selected"
        class="sg-link sg-danger"
        @click="remove"
        :disabled="hub.busy"
      >
        删除模板
      </button>
    </template>
    <button type="button" class="sg-link" :disabled="hub.busy" @click="save">存为模板</button>
  </div>
  <small v-if="message" role="status">{{ message }}</small>
</template>
