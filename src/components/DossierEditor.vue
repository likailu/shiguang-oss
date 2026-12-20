<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { get } from '../data/repository'
import { uid, tokens } from '../data/utils'
import { useHub } from '../store'
import { useRouter } from 'vue-router'
import type { Entry, Card, Fact } from '../data/types'
const props = defineProps<{ row: Entry }>()
const hub = useHub(),
  router = useRouter(),
  opened = ref(false),
  kind = ref<Card['kind']>('物品'),
  name = ref(''),
  aliases = ref(''),
  when = ref(''),
  issue = ref('')
const available = ref<Card[]>([]),
  picked = ref(''),
  query = ref(''),
  factsOpen = ref(false)
const cards = computed(() => props.row.context?.cards ?? []),
  facts = computed(() => props.row.context?.facts ?? [])
const fact = ref<Fact>({ field: '', value: '', card: '', confirmed: false }),
  index = ref(-1)
watch([opened, query, () => hub.data.revision], async (_, __, cleanup) => {
  if (!opened.value) return
  const ctrl = new AbortController()
  cleanup(() => ctrl.abort())
  try {
    const result = await get<{ items: Card[] }>(
      'catalog?q=' + encodeURIComponent(query.value),
      ctrl.signal
    )
    if (!ctrl.signal.aborted)
      available.value = result.items.filter((x) => !cards.value.some((c) => c.id === x.id))
  } catch (e) {
    if (!ctrl.signal.aborted) issue.value = (e as Error).message
  }
})
async function update(next: Card[], values: Fact[]) {
  const row = props.row
  if (hub.looking || hub.busy || hub.detail?.updatedAt !== row.updatedAt) return false
  issue.value = ''
  return hub.commit({
    entries: [
      {
        ...row,
        context: {
          cards: next.map((c) => ({
            id: c.id,
            kind: c.kind,
            name: c.name,
            date: c.date,
            aliases: c.aliases,
          })),
          facts: values,
        },
        updatedAt: new Date().toISOString(),
      },
    ],
  })
}
async function add() {
  const existing = available.value.find((c) => c.id === picked.value)
  if (!existing && !name.value.trim()) {
    issue.value = '请选择已有档案或填写新名称'
    return
  }
  const card = existing ?? {
    id: uid(),
    name: name.value.trim(),
    aliases: tokens(aliases.value),
    kind: kind.value,
    date: kind.value === '事件' ? when.value || props.row.date : undefined,
  }
  if (await update([...cards.value, card], facts.value)) {
    picked.value = ''
    query.value = ''
    name.value = aliases.value = when.value = ''
    hub.toast('已关联 · ' + card.name)
  }
}
function remove(c: Card) {
  if (
    confirm(
      '解除与「' +
        c.name +
        '」的关联？此记录上对应的档案字段会一并移出，原件和金额会保留。可在版本历史中撤销。'
    )
  )
    void update(
      cards.value.filter((x) => x.id !== c.id),
      facts.value.filter((f) => f.card !== c.id)
    )
}
function start(i = -1) {
  index.value = i
  fact.value =
    i < 0 ? { field: '', value: '', card: cards.value[0].id, confirmed: false } : { ...facts.value[i] }
  factsOpen.value = true
}
async function saveFact() {
  const f = fact.value
  if (f.start && f.end && f.start > f.end) {
    issue.value = '请核对生效日期和结束日期'
    return
  }
  const values = [...facts.value]
  values[index.value < 0 ? values.length : index.value] = {
    ...f,
    start: f.start || undefined,
    end: f.end || undefined,
    file: f.file || undefined,
    page: f.file ? f.page || 1 : 1,
  }
  if (await update(cards.value, values)) {
    factsOpen.value = false
    hub.toast('已保存档案字段')
  }
}
function view(id: string) {
  hub.inspect = ''
  router.push('/dossiers/' + id)
}
</script>
<template>
  <details class="mt-3 text-sm" @toggle="opened = ($event.target as HTMLDetailsElement).open">
    <summary>关联档案与事件{{ cards.length ? ' · ' + cards.length : '' }}</summary>
    <template v-if="opened">
      <div v-for="c in cards" :key="c.id" class="sg-flex mt-3">
        <button class="sg-link sg-grow sg-clip" @click="view(c.id)">{{ c.kind }} · {{ c.name }}</button
        ><button class="sg-link" @click="remove(c)">移出</button>
      </div>
      <div class="sg-box">
        <input placeholder="搜索已有档案或事件" class="sg-field" v-model="query" @input="picked = ''" />
        <select class="sg-field mt-2" aria-label="关联已有档案" v-model="picked">
          <option value="">新建档案或事件</option>
          <option v-for="c in available" :key="c.id" :value="c.id">
            {{ c.kind }} · {{ c.name }} {{ c.date || '' }} · {{ c.count }} 条
          </option>
        </select>
        <template v-if="!picked">
          <div class="sg-flex mt-2">
            <select v-model="kind" aria-label="档案类型">
              <option v-for="n in ['物品', '人物', '地点', '项目', '事件']" :key="n">{{ n }}</option>
            </select>
            <input
              class="sg-field sg-grow min-w-0"
              maxlength="255"
              v-model="name"
              placeholder="档案或事件名称"
            />
          </div>
          <input class="sg-field mt-2" v-model="aliases" placeholder="别名，用逗号分隔" />
          <label v-if="kind === '事件'" class="sg-label"
            >事件发生日期<input class="sg-field" type="date" v-model="when"
          /></label>
        </template>
        <button :disabled="hub.busy || hub.looking" class="sg-secondary mt-3" @click="add">
          {{ picked ? '关联到这条记录' : '新建并关联' }}
        </button>
      </div>
      <template v-if="cards.length">
        <div v-for="(f, i) in facts" :key="i" class="sg-flex my-2">
          <button class="sg-link sg-clip sg-grow" @click="start(i)">
            {{ f.field }} · {{ f.value }}
          </button>
          <button
            class="sg-link"
            @click="
              update(
                cards,
                facts.filter((_, n) => n !== i)
              )
            "
          >
            移除
          </button>
        </div>
        <button v-if="!factsOpen" class="sg-link" @click="start()">＋ 添加有来源的字段</button>
        <form v-else class="sg-box" @submit.prevent="saveFact">
          <select class="sg-field" aria-label="字段所属档案" v-model="fact.card">
            <option v-for="c in cards" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
          <input
            required
            class="sg-field mt-2"
            v-model="fact.field"
            maxlength="255"
            placeholder="字段，如电话、地址、型号"
          />
          <textarea
            required
            class="sg-field mt-2"
            v-model="fact.value"
            maxlength="2000"
            placeholder="字段内容"
          />
          <div class="sg-flex flex-wrap">
            <label class="sg-label"
              >生效日<input type="date" class="sg-field" v-model="fact.start" /></label
            ><label class="sg-label"
              >有效至（含当天）<input type="date" class="sg-field" v-model="fact.end"
            /></label>
          </div>
          <label class="sg-label"
            >信息来源<select class="sg-field" v-model="fact.file">
              <option :value="undefined">当前记录</option>
              <option v-for="f in row.files" :key="f.id" :value="f.id">{{ f.name }}</option>
            </select></label
          >
          <label v-if="fact.file" class="sg-label"
            >页码<input type="number" min="1" class="sg-field" v-model="fact.page"
          /></label>
          <label class="sg-label"><input type="checkbox" v-model="fact.confirmed" /> 已核实该值</label>
          <div class="sg-foot">
            <button type="button" class="sg-link" @click="factsOpen = false">取消</button
            ><button class="sg-secondary" :disabled="hub.busy || hub.looking">保存字段</button>
          </div>
        </form></template
      >
      <p v-if="issue" role="alert" class="sg-note">{{ issue }}</p></template
    >
  </details>
</template>
