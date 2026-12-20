<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Search, Plus, ArrowDownNarrowWide, ArrowUpNarrowWide, Tags, X } from 'lucide-vue-next'
import { useHub } from '../store'
import { repository, type Page } from '../data/repository'
import { dateLabel, flowNames } from '../data/utils'
import { get } from '../data/repository'
import { uid } from '../data/utils'
import type { SavedQuery } from '../data/types'
import BatchActions from '../components/BatchActions.vue'
import { bounds, specialPeriods } from '../data/periods'
import ExportButton from '../components/ExportButton.vue'
import RecordRow from '../components/RecordRow.vue'
const hub = useHub(),
  route = useRoute(),
  router = useRouter()
const timeline = route.name === 'timeline',
  starred = route.name === 'stars'
const category = computed({
  get: () => hub.data.categories.find((c) => c.id === route.query.category)?.id ?? '',
  set: (id: string) => {
    router.replace({ query: { ...route.query, category: id || undefined } })
  },
})
const scope = ref(String(route.query.scope || 'all')),
  metric = ref(String(route.query.metric || 'count')),
  minimum = ref(''),
  maximum = ref(''),
  hasFile = ref(false)
const search = ref(String(route.query.q || '')),
  period = ref(route.query.start ? 'range' : ''),
  reverse = ref(false),
  selected = ref<string[]>([]),
  showTags = ref(false),
  page = ref(1)
const start = ref(String(route.query.start || '')),
  end = ref(String(route.query.end || ''))
const size = 8
const result = ref<Page>(),
  loading = ref(true),
  failure = ref('')
watch(
  () => route.query.q,
  (q) => {
    search.value = String(q || '')
  }
)
const extraActive = computed(
  () =>
    scope.value !== 'all' ||
    metric.value !== 'count' ||
    minimum.value !== '' ||
    maximum.value !== '' ||
    hasFile.value
)
const params = computed(() => {
  const p = new URLSearchParams({
    scope: scope.value,
    metric: metric.value,
    hasFile: String(hasFile.value),
    page: String(page.value),
    size: String(size),
    reverse: String(reverse.value),
    favorite: String(starred),
  })
  if (search.value.trim()) p.set('q', search.value.trim())
  if (minimum.value !== '') p.set('minimum', String(minimum.value))
  if (maximum.value !== '') p.set('maximum', String(maximum.value))
  if (category.value) p.set('category', category.value)
  for (const t of selected.value) p.append('tag', t)
  const interval = bounds(period.value)
  const from = period.value === 'range' ? start.value : interval.start
  const until = period.value === 'range' ? end.value : interval.end
  if (from) p.set('start', from)
  if (until) p.set('end', until)
  return p
})
watch(
  [params, () => hub.data?.revision],
  ([query, revision], _, cleanup) => {
    loading.value = true
    failure.value = ''
    if (!revision) return
    const controller = new AbortController()
    let timer = 0
    async function loadResults() {
      try {
        const page = await repository.search(query, controller.signal)
        if (controller.signal.aborted) return
        if (page.revision === revision) result.value = page
        else if (page.revision > revision) await hub.refresh()
        if (!controller.signal.aborted && page.running) timer = window.setTimeout(loadResults, 1900)
      } catch (err) {
        if (!controller.signal.aborted) failure.value = (err as Error).message
      } finally {
        if (!controller.signal.aborted) loading.value = false
      }
    }
    timer = window.setTimeout(loadResults, search.value ? 160 : 0)
    cleanup(() => {
      window.clearTimeout(timer)
      controller.abort()
    })
  },
  { immediate: true }
)
const total = computed(() => result.value?.total ?? 0)
const max = computed(() => Math.max(1, Math.ceil(total.value / size)))
const current = computed(() => result.value?.entries ?? [])
const days = computed(() => [...new Set(current.value.map((e) => e.date))])
watch(
  [category, search, period, start, end, selected, reverse, scope, metric, minimum, maximum, hasFile],
  () => {
    page.value = 1
    picked.value = []
  }
)
watch(max, (val) => (page.value = Math.min(page.value, val)))
const picking = ref(false),
  picked = ref<string[]>([])
const pickedSet = computed(() => new Set(picked.value))
watch(
  () => hub.data.revision,
  () => {
    picked.value = []
  }
)
function toggle(id: string) {
  if (loading.value || result.value?.revision !== hub.data.revision) return
  if (pickedSet.value.has(id)) picked.value = picked.value.filter((v) => v !== id)
  else if (picked.value.length >= 10000) hub.toast('单次最多选择一万条')
  else picked.value.push(id)
}
function switchPicking() {
  picking.value = !picking.value
  picked.value = []
}
const saved = computed(() => (hub.data.prefs.queries ?? []).filter((q) => q.view === route.name))
async function saveQuery() {
  const name = prompt('为当前筛选命名。下次打开时会重新查询，相对时间会随日期更新。')?.trim()
  if (!name) return
  if (name.length > 80) return hub.toast('筛选名称最多 80 字')
  const old = saved.value.find((q) => q.name === name)
  if (old && !confirm('覆盖同名筛选吗？')) return
  const data = new URLSearchParams(params.value)
  for (const k of ['page', 'size', 'favorite']) data.delete(k)
  if (period.value !== 'range') {
    data.delete('start')
    data.delete('end')
  }
  const query: SavedQuery = {
    id: old?.id ?? uid(),
    name,
    params: data.toString(),
    period: period.value,
    view: String(route.name),
  }
  if (
    await hub.update(
      (s) => (s.prefs.queries = [...(s.prefs.queries ?? []).filter((q) => q.id !== query.id), query])
    )
  )
    hub.toast('筛选已保存')
}
async function removeQuery(q: SavedQuery) {
  if (!confirm('删除筛选「' + q.name + '」？记录将保留。')) return
  if (await hub.update((s) => (s.prefs.queries = s.prefs.queries?.filter((v) => v.id !== q.id))))
    hub.toast('筛选已删除')
}
function loadQuery(q: SavedQuery) {
  const p = new URLSearchParams(q.params)
  const cat = p.get('category')
  if (cat && !hub.data.categories.some((c) => c.id === cat))
    return hub.toast('筛选中的分类已删除，请重新保存')
  search.value = p.get('q') ?? ''
  router.replace({ query: { category: cat || undefined, q: search.value || undefined } })
  metric.value = p.get('metric') ?? 'count'
  scope.value = p.get('scope') ?? 'all'
  reverse.value = p.get('reverse') === 'true'
  hasFile.value = p.get('hasFile') === 'true'
  minimum.value = p.get('minimum') ?? ''
  maximum.value = p.get('maximum') ?? ''
  start.value = p.get('start') ?? ''
  end.value = p.get('end') ?? ''
  period.value = q.period
  selected.value = p.getAll('tag')
  showTags.value = extraActive.value
  page.value = 1
}
function clear() {
  router.replace({ query: {} })
  scope.value = 'all'
  metric.value = 'count'
  minimum.value = maximum.value = ''
  hasFile.value = false
  period.value = ''
  search.value = ''
  selected.value = []
  showTags.value = false
}
function flip(p: number) {
  page.value = p
  window.scrollTo(0, 0)
}
</script>
<template>
  <div class="sg-head">
    <h1 class="sg-grow">{{ timeline ? '时间轴' : starred ? '我的收藏' : '数据中心' }}</h1>
    <button class="sg-primary" @click="hub.create('', category)"><Plus />新建记录</button>
  </div>
  <div class="tags-block mb-2" v-if="saved.length">
    <span v-for="q in saved" :key="q.id" class="sg-flex max-w-full">
      <button class="pill sg-clip" @click="loadQuery(q)">{{ q.name }}</button>
      <button class="sg-link" :aria-label="'删除筛选 ' + q.name" @click="removeQuery(q)"><X /></button>
    </span>
  </div>
  <div class="sg-filter">
    <div class="sg-field">
      <Search /><input
        v-model="search"
        type="search"
        aria-label="搜索记录"
        maxlength="500"
        placeholder="搜索标题、正文、标签或附件"
      />
    </div>
    <select aria-label="分类筛选" v-model="category">
      <option value="">全部分类</option>
      <option v-for="c in hub.data.categories" :key="c.id" :value="c.id">{{ c.name }}</option>
    </select>
    <select aria-label="时间范围" v-model="period">
      <option value="">全部时间</option>
      <option value="7">最近 7 天</option>
      <option value="30">最近 30 天</option>
      <option v-for="(label, k) in specialPeriods" :key="k" :value="k">{{ label }}</option>
      <option value="range">自定义日期</option>
    </select>
    <button class="sg-secondary" :aria-pressed="showTags" @click="showTags = !showTags">
      <Tags />筛选{{ selected.length || '' }}
    </button>
  </div>
  <div class="sg-filter" v-if="period === 'range'">
    <input class="sg-field" type="date" v-model="start" :max="end" aria-label="开始日期" />至
    <input class="sg-field" type="date" v-model="end" :min="start" aria-label="结束日期" />
  </div>
  <div v-if="showTags" class="sg-filter advanced">
    <select v-model="scope" aria-label="数据来源">
      <option value="all">全部来源</option>
      <option value="personal">个人记录</option>
      <option value="sample">示例记录</option>
    </select>
    <select v-model="metric" aria-label="收支筛选">
      <option value="count">全部类型</option>
      <option value="net">净支出明细</option>
      <option v-for="(label, key) in flowNames" :value="key === 'expense' ? 'cost' : key" :key="key">
        {{ label }}
      </option>
      <option value="km">跑步</option>
    </select>
    <input
      class="sg-field"
      type="number"
      v-model="minimum"
      min="0"
      placeholder="最低金额"
      aria-label="最低金额"
    />
    <input
      class="sg-field"
      type="number"
      v-model="maximum"
      min="0"
      placeholder="最高金额"
      aria-label="最高金额"
    />
    <label><input type="checkbox" v-model="hasFile" /> 有附件</label>
  </div>
  <div v-if="showTags || selected.length" class="tags-block">
    <label class="tag-option" v-for="t in showTags ? hub.data.tags : selected" :key="t"
      ><input v-model="selected" type="checkbox" :value="t" />{{ t }}</label
    >
    <small v-if="selected.length > 1">匹配全部已选标签</small
    ><button class="sg-link" @click="router.push('/settings/categories')">管理标签</button>
  </div>
  <div class="sg-index flex-wrap">
    <span aria-live="polite">{{
      loading ? '正在查询…' : (result?.fuzzy ? '相近结果 · ' : '') + '共 ' + total + ' 条记录'
    }}</span><span class="sg-grow" />
    <button
      v-if="search || category || period || selected.length || extraActive"
      class="sg-link"
      @click="clear"
    >
      <X />清空筛选
    </button>
    <button
      class="sg-link"
      v-if="!picking && (showTags || category || period || search || extraActive || selected.length)"
      :disabled="hub.busy || loading || !!failure"
      @click="saveQuery"
    >
      保存筛选
    </button>
    <button class="sg-link" @click="switchPicking" :aria-pressed="picking">
      {{ picking ? '退出多选' : '多选' }}
    </button>
    <ExportButton
      :params="params"
      :ids="picking ? picked : undefined"
      :disabled="loading || !total || !!failure"
    />
    <button class="sg-link" @click="reverse = !reverse">
      {{ reverse ? '最早在前' : '最新在前' }}<ArrowUpNarrowWide v-if="reverse" /><ArrowDownNarrowWide
        v-else
      />
    </button>
  </div>
  <BatchActions
    v-if="picking"
    v-model="picked"
    :params="params"
    :rows="current"
    :total="total"
    :revision="result?.revision"
    :loading="loading || !!failure"
    @done="switchPicking"
  />
  <p class="sg-note" v-if="!loading && search && result?.incomplete">
    当前范围有 {{ result.incomplete }} 个附件尚未完整识别。<button
      class="sg-link"
      @click="router.push('/files')"
    >
      查看文件
    </button>
  </p>
  <div v-if="failure" class="sg-empty">{{ failure }}</div>
  <div v-else-if="!current.length && !loading" class="sg-empty">
    <Search />{{
      starred && !search && !extraActive && !category && !period && !selected.length
        ? '点亮记录旁的星标，就能在这里找到它'
        : '没有匹配的记录，试试更短的关键词或清空筛选'
    }}
  </div>
  <template v-else-if="timeline">
    <section class="sg-day" v-for="d in days" :key="d">
      <h3>{{ dateLabel(d) }} · 星期{{ '日一二三四五六'[new Date(d + 'T12:00').getDay()] }}</h3>
      <RecordRow
        v-for="r in current.filter((e) => e.date === d)"
        :key="r.id"
        :row="r"
        :picking="picking"
        :checked="pickedSet.has(r.id)"
        @toggle="toggle(r.id)"
        :terms="result?.terms"
        :match-text="result?.snippets?.[r.id]"
        :hit="result?.hits?.[r.id]"
        timeline
      />
    </section>
  </template>
  <div v-else>
    <RecordRow
      v-for="r in current"
      :key="r.id"
      :row="r"
      :picking="picking"
      :checked="pickedSet.has(r.id)"
      @toggle="toggle(r.id)"
      :terms="result?.terms"
      :match-text="result?.snippets?.[r.id]"
      :hit="result?.hits?.[r.id]"
    />
  </div>
  <div class="sg-foot" v-if="max > 1">
    <button class="sg-secondary" :disabled="page === 1" @click="flip(page - 1)">上一页</button>
    <span class="sg-grow" /><small>{{ page }} / {{ max }}</small>
    <button class="sg-secondary" :disabled="page === max" @click="flip(page + 1)">下一页</button>
  </div>
</template>
