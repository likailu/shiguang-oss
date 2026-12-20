<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Search, ArrowLeft } from 'lucide-vue-next'
import { get, send, repository } from '../data/repository'
import { day, tokens } from '../data/utils'
import type { Card, Entry, SourceFact } from '../data/types'
import RecordRow from '../components/RecordRow.vue'
import { useHub } from '../store'
const hub = useHub(),
  route = useRoute(),
  router = useRouter(),
  key = computed(() => String(route.params.key || ''))
const query = ref(''),
  at = ref(day()),
  error = ref(''),
  page = ref(1),
  loading = ref(false),
  editing = ref(false),
  name = ref(''),
  aliases = ref(''),
  when = ref('')
interface Result {
  items?: Card[]
  entries?: Entry[]
  card?: Card
  facts?: SourceFact[]
  total: number
  revision: number
}
const data = ref<Result>()
const max = computed(() => Math.ceil((data.value?.total ?? 0) / (key.value ? 12 : 50)))
watch([key, query, at], () => {
  page.value = 1
  editing.value = false
})
watch(
  [key, query, at, page, () => hub.data.revision],
  async (_, __, cleanup) => {
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    error.value = ''
    loading.value = true
    data.value = undefined
    const p = new URLSearchParams({ page: String(page.value) })
    if (key.value) {
      p.set('key', key.value)
      p.set('at', at.value || day())
    } else p.set('q', query.value)
    try {
      const value = await get<Result>('catalog?' + p, ctrl.signal)
      if (!ctrl.signal.aborted) {
        data.value = value
        if (max.value && max.value < page.value) page.value = max.value
      }
    } catch (e) {
      if (!ctrl.signal.aborted) error.value = (e as Error).message
    } finally {
      if (!ctrl.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)
function edit(c: Card) {
  name.value = c.name
  aliases.value = c.aliases.join('，')
  when.value = c.date || ''
  editing.value = true
}
async function rename() {
  const c = data.value?.card
  if (!c || !name.value.trim()) return
  if (
    await hub.write((revision) =>
      send('catalog', 'POST', {
        revision,
        card: {
          ...c,
          name: name.value.trim(),
          aliases: tokens(aliases.value),
          date: when.value || undefined,
        },
      })
    )
  ) {
    editing.value = false
    hub.toast('关联记录已更新')
  }
}
async function source(f: SourceFact) {
  if (f.file) {
    try {
      const { entry } = await repository.detail(f.record)
      const file = entry.files.find((x) => x.id === f.file)
      if (file) {
        hub.preview = { ...file, page: f.page }
        return
      }
    } catch {
      hub.toast('未找到原件')
    }
  }
  hub.inspect = f.record
}
</script>
<template>
  <div class="sg-head">
    <button v-if="key" class="sg-ico" aria-label="返回档案" @click="router.push('/dossiers')">
      <ArrowLeft />
    </button>
    <h1 class="sg-grow sg-clip">{{ data?.card?.name || '档案与事件' }}</h1>
    <button class="sg-link" v-if="data?.card" @click="edit(data.card)">编辑档案</button>
  </div>
  <template v-if="!key">
    <div class="sg-filter">
      <div class="sg-field">
        <Search /><input type="search" placeholder="搜索名称、别名或事件" v-model="query" />
      </div>
    </div>
    <p class="sg-note">打开任意个人记录，在「关联档案与事件」里新建或添加材料。同名档案分开显示。</p>
    <button
      class="sg-source"
      v-for="c in data?.items"
      :key="c.id"
      @click="router.push('/dossiers/' + c.id)"
    >
      <small>{{ c.kind }}</small><span class="sg-grow sg-clip"
        >{{ c.name }}　<small>{{ c.aliases.join(' · ') }}</small></span
      ><time>{{ c.date }}</time> {{ c.count }} 条
    </button>
  </template>
  <template v-if="data?.card">
    <form v-if="editing" class="sg-box" @submit.prevent="rename">
      <label class="sg-label"
        >名称<input class="sg-field" required maxlength="255" v-model="name"
      /></label>
      <label class="sg-label">别名<input class="sg-field" v-model="aliases" /></label>
      <label class="sg-label" v-if="data.card.kind === '事件'"
        >发生日期<input type="date" class="sg-field" v-model="when"
      /></label>
      <div class="sg-foot">
        <button type="button" class="sg-link" @click="editing = false">取消</button
        ><button class="sg-primary">保存更改</button>
      </div>
    </form>
    <div class="sg-flex flex-wrap">
      <small class="sg-grow"
        >{{ data.card.kind }} · {{ data.card.date || '' }} {{ data.card.aliases.join('、') }}</small
      ><label
        >查看截至 <input class="sg-field" type="date" aria-label="档案生效日期" v-model="at"
      /></label>
    </div>
    <section v-if="data.facts?.length" class="sg-box">
      <div v-for="(f, i) in data.facts" :key="i" class="mb-3 break-all">
        <strong>{{ f.field }}　{{ f.value }}</strong
        >　<small>{{ f.status }} · {{ f.start || '日期待核对' }} 至 {{ f.end || '未指定' }}</small
        ><br />
        <button class="sg-link" @click="source(f)">
          查看来源 · {{ f.title }}{{ f.file ? ' · 第 ' + f.page + ' 页' : '' }}
        </button>
      </div>
    </section>
    <div class="sg-index">相关材料 · {{ data.total }} 条</div>
    <div v-for="row in data.entries" :key="row.id">
      <div class="tags-block mt-2">
        <button
          class="pill"
          v-for="c in row.context?.cards.filter((c) => c.id !== key)"
          :key="c.id"
          @click="router.push('/dossiers/' + c.id)"
        >
          {{ c.date }} {{ c.name }}
        </button>
      </div>
      <RecordRow :row="row" />
    </div>
  </template>
  <div v-if="loading || error || !data?.total" class="sg-empty">
    {{ error || (loading ? '正在读取…' : '还没有匹配的档案') }}
  </div>
  <div v-if="max > 1" class="sg-foot">
    <button class="sg-secondary" :disabled="page <= 1" @click="page--">上一页</button
    ><span class="sg-grow" />{{ page }} / {{ max
    }}<button class="sg-secondary" :disabled="page >= max" @click="page++">下一页</button>
  </div>
</template>
