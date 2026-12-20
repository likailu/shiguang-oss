<script setup lang="ts">
import { computed, ref } from 'vue'
import { useHub } from '../store'
import type { Entry, Flow } from '../data/types'
import type { Candidate } from '../data/review'
import { uid, flowNames, money } from '../data/utils'
const props = defineProps<{ row: Entry; candidate?: Candidate }>()
const hub = useHub(),
  opened = ref(false),
  keep = ref(true),
  busy = ref(false),
  issue = ref('')
type Line = { id: string; flow: Flow; amount: number | null; date: string; include: boolean }
const lines = ref<Line[]>([])
function add(flow: Flow = 'refund', amount: number | null = null, include = true) {
  lines.value.push({ id: uid(), flow, amount, include, date: props.candidate?.date || props.row.date })
}
function start() {
  opened.value = true
  issue.value = ''
  lines.value = []
  keep.value = props.row.booked !== false
  const options = props.candidate?.amounts ?? []
  if (options.length)
    for (const item of options)
      add(
        item.flow,
        item.amount,
        item.flow !== 'pending' &&
          !(props.row.cost === item.amount && (props.row.flow ?? 'expense') === item.flow)
      )
  else add(props.row.cost != null ? 'refund' : 'expense')
}
const selected = computed(() => lines.value.filter((l) => l.include))
const net = computed(
  () =>
    [
      ...selected.value,
      ...(keep.value ? [{ flow: props.row.flow ?? 'expense', amount: props.row.cost }] : []),
    ].reduce(
      (s, x) =>
        s +
        Math.round((x.amount ?? 0) * 100) * (x.flow === 'expense' ? 1 : x.flow === 'refund' ? -1 : 0),
      0
    ) / 100
)
async function save() {
  const { row, candidate: c } = props
  if (
    !selected.value.length ||
    selected.value.some(
      (x) =>
        !x.date ||
        typeof x.amount !== 'number' ||
        x.amount <= 0 ||
        x.amount > 999999999999 ||
        Math.abs(x.amount * 100 - Math.round(x.amount * 100)) > 0.00001 ||
        x.flow === 'pending'
    )
  ) {
    issue.value = '请核对所选明细的日期、正金额和方向'
    return
  }
  if (hub.busy || hub.looking || busy.value || row.updatedAt !== hub.detail?.updatedAt) return
  if (
    !confirm('将新增 ' + selected.value.length + ' 笔已确认收支，并保留原件。请确认没有与已有记录重复。')
  )
    return
  busy.value = true
  try {
    const at = new Date().toISOString()
    const entries: Entry[] = selected.value.map((x) => {
      const order = c?.order || row.metadata['订单号']
      const metadata: Record<string, string> = {}
      if (order) metadata['订单号'] = order
      if (c?.merchant) metadata['商家'] = c.merchant
      if (c?.quote != null) metadata['报价'] = money(c.quote)
      if (c) metadata['凭证位置'] = c.name + ' · 第 ' + c.page + ' 页'
      return {
        ...row,
        id: x.id,
        title: (flowNames[x.flow] + ' · ' + (c?.merchant || row.title)).slice(0, 255),
        text:
          '来自 ' +
          row.title +
          (order ? ' · 订单号 ' + order : '') +
          (c ? ' · ' + metadata['凭证位置'] : ''),
        partOf: row.id,
        context: row.context ? { cards: row.context.cards, facts: [] } : undefined,
        flow: x.flow,
        date: x.date,
        cost: x.amount,
        metadata,
        files: [],
        favorite: false,
        km: null,
        createdAt: at,
        updatedAt: at,
        booked: true,
        organized: true,
        later: undefined,
      }
    })
    const links = entries.map((e) => [row.id, e.id])
    if (row.cost != null && keep.value !== (row.booked !== false))
      entries.push({ ...row, booked: keep.value, updatedAt: at })
    const reviewed = c
      ? { record: row.id, file: c.file, page: c.page, part: c.part, token: c.token }
      : undefined
    if (await hub.commit({ entries, links, reviewed })) {
      opened.value = false
      hub.toast('已保存收支明细，可整组撤销')
    } else issue.value = hub.message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button v-if="!opened" class="sg-link mt-2" @click="start">
    {{ candidate ? '逐笔确认付款与退款' : '补记付款或退款' }}
  </button>
  <section v-else class="sg-box text-sm">
    <div class="sg-flex">
      <strong class="sg-grow">分笔收支</strong
      ><button class="sg-link" @click="opened = false">取消</button>
    </div>
    <label v-if="row.cost != null" class="sg-label"
      ><input type="checkbox" v-model="keep" /> 原记录 {{ money(row.cost) }} 继续计入统计</label
    >
    <div v-for="x in lines" :key="x.id" class="line">
      <input type="checkbox" aria-label="计入本笔" v-model="x.include" />
      <select v-model="x.flow" aria-label="明细类型">
        <option v-for="(name, flow) in flowNames" :key="flow" :value="flow">{{ name }}</option>
      </select>
      <input
        type="number"
        min="0.01"
        step="0.01"
        v-model.number="x.amount"
        class="sg-field"
        placeholder="金额"
        aria-label="明细金额"
      />
      <input type="date" class="sg-field when" v-model="x.date" aria-label="明细日期" />
    </div>
    <button class="sg-link mt-2" @click="add('expense')">＋ 付款</button>　<button
      class="sg-link"
      @click="add('refund')"
    >
      ＋ 退款
    </button>
    <p class="sg-note">本次净支出 {{ money(net) }} · 仅含上方勾选的付款和退款。请核对每笔实际日期。</p>
    <p v-if="issue" role="alert">{{ issue }}</p>
    <button
      class="sg-primary"
      :disabled="busy || hub.busy || hub.looking || !selected.length"
      @click="save"
    >
      保存 {{ selected.length }} 笔明细
    </button>
  </section>
</template>
<style scoped>
.line {
  display: grid;
  grid-template-columns: 18px auto minmax(0, 1fr);
  align-items: center;
  gap: 6px;
  margin-top: 12px;
}
.when {
  grid-column: 2/4;
}
.line input {
  min-width: 0;
}
</style>
