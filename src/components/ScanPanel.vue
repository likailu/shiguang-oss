<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, computed } from 'vue'
import { scanNames, type Attachment, type Scan } from '../data/types'
import { repository } from '../data/repository'
import { useHub } from '../store'
import QuickCopy from './QuickCopy.vue'
import Highlight from './Highlight.vue'
const props = defineProps<{ file: Attachment }>()
const emit = defineEmits<{ page: [n: number] }>()
const hub = useHub()
const value = ref<Scan>(),
  error = ref(''),
  editing = ref(false),
  draft = ref(''),
  show = ref(!!props.file.terms?.length),
  busy = ref(false),
  cloud = ref(false)
const active = computed(() => ['running', 'queued'].includes(value.value?.status || ''))
let timer = 0,
  closed = false,
  seq = 0
async function load(page = 1) {
  clearTimeout(timer)
  const n = ++seq
  try {
    const res = await repository.scan(props.file.id, page)
    if (closed || n !== seq) return
    value.value = res
    error.value = ''
    emit('page', res.page)
    if (active.value) timer = window.setTimeout(() => load(res.page), 1300)
  } catch (e) {
    if (!closed) error.value = (e as Error).message
  }
}
async function retry() {
  busy.value = true
  try {
    await repository.retry(props.file.id)
    await load()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function edit() {
  draft.value = value.value?.text || ''
  editing.value = show.value = true
}
async function save() {
  const row = value.value
  if (!row || !draft.value.trim()) return
  busy.value = true
  try {
    if (
      await hub.write((revision) =>
        repository.correct(props.file.id, {
          revision,
          page: row.page,
          text: draft.value,
          token: row.token,
        })
      )
    ) {
      editing.value = false
      await load(row.page)
    } else error.value = hub.message
  } finally {
    busy.value = false
  }
}
function canClose() {
  return !editing.value || draft.value === value.value?.text || confirm('放弃未保存的文字修改？')
}
defineExpose({ canClose })
onMounted(() => {
  load(props.file.page || 1)
  repository
    .vision()
    .then((v) => (cloud.value = v.enabled))
    .catch(() => {})
})
onBeforeUnmount(() => {
  closed = true
  clearTimeout(timer)
})
</script>
<template>
  <section v-if="value" class="scan-box">
    <div class="sg-flex scan-tools">
      <button class="sg-link" @click="show = !show" :disabled="editing">
        {{ show ? '收起文字' : '识别文字' }}
      </button>
      <small class="sg-grow" aria-live="polite"
        >{{ scanNames[value.status] }}{{ value.engine ? ' · ' + value.engine : '' }}
        {{ active && value.total ? value.done + '/' + value.total : '' }}</small
      >
      <template v-if="value.total > 1"
        ><button class="sg-link" @click="load(value.page - 1)" :disabled="editing || value.page <= 1">
          上一页
        </button>
        <label
          ><input
            aria-label="定位页码"
            type="number"
            :min="1"
            :max="value.total"
            :disabled="editing"
            :value="value.page"
            @change="load(Number(($event.target as HTMLInputElement).value) || 1)"
          />
          / {{ value.total }}</label
        >
        <button
          class="sg-link"
          @click="load(value.page + 1)"
          :disabled="editing || value.page >= value.total"
        >
          下一页
        </button></template
      >
      <template v-if="!active && !editing"
        ><button class="sg-link" @click="edit">修正文字</button>
        <button class="sg-link" :disabled="busy" @click="retry">
          {{ value.status === 'idle' ? '开始识别' : '重新识别' }} ·
          {{ cloud && !value.localOnly ? 'DeepSeek 优先' : '本机' }}
        </button></template
      >
    </div>
    <p v-if="value.warning || value.note" class="sg-note">{{ value.warning || value.note }}</p>
    <template v-if="editing">
      <textarea v-model="draft" aria-label="修正识别文字" class="sg-field" rows="5" maxlength="100000" />
      <div class="sg-foot">
        <small class="sg-grow">修正仅影响检索，保留原件。</small
        ><button class="sg-link" :disabled="busy" @click="editing = false">取消</button
        ><button class="sg-primary" :disabled="busy || !draft.trim()" @click="save">保存修正</button>
      </div></template
    >
    <QuickCopy v-if="show && !editing" :text="value.text" label="识别文字" />
    <div class="scan-text" v-if="show && !editing">
      <Highlight :text="value.text || '该页暂无文字'" :terms="file.terms" />
    </div>
  </section>
  <p class="sg-note" v-if="error" role="alert">{{ error }}</p>
</template>
<style scoped>
.scan-box {
  font-size: 13px;
  margin-bottom: 14px;
}
.scan-tools {
  flex-wrap: wrap;
  gap: 12px;
}
.scan-tools input {
  max-width: 68px;
  background: var(--sg-side);
  padding: 4px;
  border-radius: 6px;
}
.scan-text {
  white-space: pre-wrap;
  max-height: 23vh;
  overflow: auto;
  overflow-wrap: anywhere;
  background: var(--sg-side);
  border-radius: 10px;
  padding: 12px;
  margin-top: 10px;
  line-height: 1.7;
}
</style>
