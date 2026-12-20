<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { Inbox, RefreshCw } from 'lucide-vue-next'
import { useHub } from '../store'
import { scanNames } from '../data/types'
import { get, send } from '../data/repository'
import type { Entry } from '../data/types'
import RecordRow from '../components/RecordRow.vue'
import Duplicates from '../components/Duplicates.vue'
const tabs = {
  review: '识别待确认',
  money: '金额待确认',
  duplicates: '可能重复',
  failed: '识别异常',
  sort: '待归类',
  idle: '待启动',
  later: '稍后处理',
}
const help = {
  review: '打开记录逐笔核对识别建议，确认后才计入收支。',
  money: '打开记录并编辑金额类型，待确认金额单独统计。',
  duplicates: '',
  failed: '打开失败或部分完成的附件可以重试或修正。',
  idle: '暂停和未启动的识别任务，可逐个打开处理。',
  later: '明天自动重新显示，也可以立即恢复。',
  sort: '包括「未分类」下的记录和没有标签的导入记录。可调整分类或添加标签。',
}
type Kind = keyof typeof tabs
type Queue = {
  revision: number
  counts: Record<Kind, number>
  entries: Entry[]
  files: Record<string, { id: string; status: keyof typeof scanNames }[]>
  running: boolean
}
const hub = useHub(),
  kind = ref<Kind>('review'),
  result = ref<Queue>(),
  page = ref(1),
  reload = ref(0),
  loading = ref(true),
  error = ref('')
const max = computed(() => Math.max(1, Math.ceil((result.value?.counts[kind.value] ?? 0) / 10)))
watch(kind, () => (page.value = 1))
watch(
  [kind, page, reload, () => hub.data.revision, () => hub.preview?.id],
  async (_, __, cleanup) => {
    const ctrl = new AbortController()
    let timer = 0
    cleanup(() => {
      ctrl.abort()
      clearTimeout(timer)
    })
    loading.value = true
    error.value = ''
    try {
      const data = await get<Queue>(
        'inbox?kind=' + (kind.value === 'duplicates' ? 'review' : kind.value) + '&page=' + page.value,
        ctrl.signal
      )
      if (ctrl.signal.aborted) return
      if (data.revision > hub.data.revision) {
        await hub.refresh()
        return
      }
      result.value = data
      page.value = Math.min(max.value, page.value)
      if (data.running) timer = window.setTimeout(() => reload.value++, 4000)
    } catch (e) {
      if (!ctrl.signal.aborted) error.value = (e as Error).message
    } finally {
      if (!ctrl.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)
async function handle(id: string, mode: string) {
  if (await hub.write((revision) => send('triage', 'POST', { id, revision, mode })))
    hub.toast(mode === 'later' ? '已推迟到明天' : mode === 'done' ? '已确认归类' : '已恢复待处理')
}
function preview(row: Entry, id: string) {
  const file = row.files.find((f) => f.id === id)
  if (file) hub.preview = file
}
</script>
<template>
  <div class="sg-head">
    <h1 class="sg-grow">待处理</h1>
    <button class="sg-secondary" :disabled="loading" @click="reload++"><RefreshCw />刷新</button>
  </div>
  <div class="tags-block">
    <button v-for="(name, k) in tabs" :key="k" class="pill" :aria-pressed="kind === k" @click="kind = k">
      {{ name }} · {{ result?.counts[k] ?? (result ? 0 : '…') }}
    </button>
  </div>
  <p v-if="help[kind]" class="sg-note">{{ help[kind] }}</p>
  <p v-if="error" role="alert" class="sg-note">{{ error }}</p>
  <Duplicates v-if="kind === 'duplicates'" :key="reload" />
  <template v-else-if="!error">
    <div v-if="loading" class="sg-empty">正在检查个人记录…</div>
    <template v-else-if="result?.entries.length">
      <div v-for="row in result.entries" :key="row.id">
        <RecordRow :row="row" />
        <div class="sg-flex flex-wrap my-2">
          <template v-if="kind === 'failed' || kind === 'idle'"
            ><button
              v-for="f in result.files[row.id]?.filter(
                (x) => (x.status === 'idle') === (kind === 'idle')
              )"
              :key="f.id"
              class="sg-link sg-clip max-w-full"
              @click="preview(row, f.id)"
            >
              {{ scanNames[f.status] }} · {{ row.files.find((x) => x.id === f.id)?.name }}
            </button></template
          >
          <span class="sg-grow" /><button
            v-if="kind === 'sort'"
            class="sg-link"
            @click="handle(row.id, 'done')"
          >
            确认归类
          </button>
          <button class="sg-link" @click="handle(row.id, kind === 'later' ? 'reopen' : 'later')">
            {{ kind === 'later' ? '立即恢复' : '稍后处理' }}
          </button>
        </div>
      </div>
      <div class="sg-foot" v-if="max > 1">
        <button class="sg-secondary" :disabled="page <= 1" @click="page--">上一页</button
        ><span class="sg-grow" /><small>{{ page }} / {{ max }}</small
        ><button class="sg-secondary" :disabled="page >= max" @click="page++">下一页</button>
      </div>
    </template>
    <div v-else class="sg-empty"><Inbox />这里没有待处理的记录</div>
  </template>
</template>
