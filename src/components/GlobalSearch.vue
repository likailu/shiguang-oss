<script setup lang="ts">
import { ref, watch, onMounted } from 'vue'
import { Search, X, Clock3 } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { useHub } from '../store'
import { repository, type Page } from '../data/repository'
import { dateLabel } from '../data/utils'
import Highlight from './Highlight.vue'
const hub = useHub(),
  router = useRouter(),
  modal = ref<HTMLDialogElement>(),
  input = ref<HTMLInputElement>()
const query = ref(''),
  result = ref<Page>(),
  cursor = ref(0),
  history = ref<string[]>([]),
  error = ref('')
try {
  if (!hub.data.access.unlocked && !hub.data.access.protected)
    history.value = JSON.parse(sessionStorage.getItem('sg-search') || '[]')
} catch {}
function saveHistory(newValue?: string) {
  history.value = newValue ? [...new Set([newValue, ...history.value])].slice(0, 6) : []
  try {
    if (!hub.data.access.unlocked && !hub.data.access.protected)
      sessionStorage.setItem('sg-search', JSON.stringify(history.value))
  } catch {}
}
function close() {
  hub.showSearch = false
}
function choose(id?: string) {
  if (query.value.trim()) saveHistory(query.value.trim())
  const hit = id ? result.value?.hits?.[id] : undefined
  const file = result.value?.entries.find((r) => r.id === id)?.files.find((f) => f.id === hit?.file)
  if (file) {
    hub.preview = { ...file, page: hit?.page, terms: result.value?.terms }
    return
  }
  close()
  if (id) hub.inspect = id
  else router.push({ name: 'library', query: { q: query.value.trim() || undefined } })
}
function move(by: number) {
  const n = result.value?.entries.length || 0
  if (n) cursor.value = (cursor.value + n + by) % n
}
watch(
  [query, () => hub.data?.revision],
  ([value, revision], _, cleanup) => {
    if (!revision) return
    const ctrl = new AbortController()
    cursor.value = 0
    error.value = ''
    result.value = undefined
    let timer = 0
    async function loadResults() {
      try {
        const res = await repository.search(
          new URLSearchParams({ q: value.trim(), size: '6' }),
          ctrl.signal
        )
        if (!ctrl.signal.aborted) result.value = res
        if (!ctrl.signal.aborted && res.running) timer = window.setTimeout(loadResults, 1900)
      } catch {
        if (!ctrl.signal.aborted) error.value = '检索失败，请稍后重试'
      }
    }
    timer = window.setTimeout(loadResults, value ? 140 : 0)
    cleanup(() => {
      clearTimeout(timer)
      ctrl.abort()
    })
  },
  { immediate: true }
)
onMounted(() => {
  modal.value?.showModal()
  input.value?.focus()
})
</script>
<template>
  <dialog
    ref="modal"
    class="sg-pop search-pop"
    aria-label="全局搜索"
    @cancel.prevent="close"
    @click.self="close"
  >
    <div>
      <div class="sg-flex">
        <Search /><input
          ref="input"
          v-model="query"
          autofocus
          class="sg-grow"
          type="search"
          aria-label="全局搜索"
          placeholder="搜标题、正文、标签或文件…"
          maxlength="500"
          @keydown.down.prevent="move(1)"
          @keydown.up.prevent="move(-1)"
          @keydown.enter.prevent="!$event.isComposing && choose(result?.entries[cursor]?.id)"
        />
        <button class="sg-ico" aria-label="关闭搜索" @click="close"><X /></button>
      </div>
      <div class="tags-block" v-if="!query && history.length">
        <Clock3 /><button class="pill" v-for="word in history" :key="word" @click="query = word">
          {{ word }}</button
        ><button class="sg-link" @click="saveHistory()">清空历史</button>
      </div>
      <div class="sg-index" aria-live="polite">
        {{
          error ||
          (!result
            ? '正在查找…'
            : !query
              ? '最近记录'
              : result.fuzzy
                ? '相近结果 · ' + result.total + ' 条'
                : '找到 ' + result.total + ' 条')
        }}
      </div>
      <button
        v-for="(row, i) in result?.entries"
        :key="row.id"
        class="hit"
        :class="{ selected: cursor === i }"
        @mousemove="cursor = i"
        @click="choose(row.id)"
      >
        <span class="sg-grow sg-clip"
          ><strong><Highlight :text="row.title" :terms="result?.terms" /></strong>
          <span class="sg-preview sg-clip"
            ><template v-if="result?.hits?.[row.id]?.file"
              >第 {{ result.hits[row.id].page }} 页 · </template
            ><Highlight
              :text="result?.snippets?.[row.id] || row.text || row.files.map((f) => f.name).join('、')"
              :terms="result?.terms" /></span
        ></span>
        <small>{{ row.source === '示例' ? '示例 · ' : '' }}{{ dateLabel(row.date) }}</small>
      </button>
      <p class="sg-note" v-if="query && result?.incomplete">
        还有 {{ result.incomplete }} 个附件尚未完整识别。
      </p>
      <p v-if="result && !result.total" class="sg-note">没有匹配的记录，试试更短的关键词。</p>
      <div class="sg-foot">
        <button class="sg-link sg-grow" @click="choose()">在数据中心筛选</button
        ><small>↑ ↓ 选择　Enter 打开　Esc 关闭</small>
      </div>
    </div>
  </dialog>
</template>
<style scoped>
.search-pop {
  width: min(600px, 94vw);
  margin-top: clamp(20px, 12vh, 125px);
}
input {
  border: 0;
  background: transparent;
  outline: none;
  font-size: 16px;
}
.hit {
  display: flex;
  width: 100%;
  padding: 9px 12px;
  justify-content: flex-start;
  gap: 12px;
}
.hit.selected {
  background: var(--sg-active);
}
.hit small {
  flex: none;
}
.sg-link.sg-grow {
  justify-content: flex-start;
}
</style>
