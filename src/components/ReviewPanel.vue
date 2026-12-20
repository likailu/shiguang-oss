<script setup lang="ts">
import Ledger from './Ledger.vue'
import { computed, ref, watch } from 'vue'
import { useHub } from '../store'
import { repository, send } from '../data/repository'
import type { Entry } from '../data/types'
import type { Review } from '../data/review'
import { flowNames, money, uid } from '../data/utils'
const props = defineProps<{ row: Entry }>()
const hub = useHub(),
  data = ref<Review>(),
  issue = ref(''),
  pick = ref(-1),
  useDate = ref(false)
const candidate = computed(() => data.value?.items[0])
const selected = computed(() => candidate.value?.amounts?.[pick.value])
watch(
  [() => props.row.id, () => hub.data.revision, () => hub.preview?.id],
  ([id, rev], _, cleanup) => {
    let stop = false,
      timer = 0
    data.value = undefined
    issue.value = ''
    useDate.value = false
    cleanup(() => {
      stop = true
      clearTimeout(timer)
    })
    async function load() {
      try {
        const result = await repository.review(id)
        if (stop) return
        if (rev !== result.revision) {
          await hub.refresh()
          return
        }
        const item = result.items[0]
        if (
          item?.part !== candidate.value?.part ||
          item?.file !== candidate.value?.file ||
          item?.page !== candidate.value?.page ||
          item?.token !== candidate.value?.token
        ) {
          useDate.value = false
          pick.value =
            item?.amounts?.length === 1 &&
            item.amounts[0].flow !== 'pending' &&
            item.matches.length === 0 &&
            (item.parts > 1 || props.row.cost == null)
              ? 0
              : -1
        }
        data.value = result
        if (result.pending) timer = window.setTimeout(load, 1550)
      } catch {
        if (!stop) issue.value = '暂时无法读取识别结果'
      }
    }
    void load()
  },
  { immediate: true }
)
function preview() {
  const item = candidate.value
  const file = props.row.files.find((f) => f.id === item?.file)
  if (file) hub.preview = { ...file, page: item?.page }
}
function bookLabel(item: Pick<Entry, 'flow' | 'booked' | 'cost' | 'date'>) {
  return (
    item.date +
    ' · ' +
    flowNames[item.flow ?? 'expense'] +
    ' ' +
    money(item.cost!) +
    (item.booked === false ? '（不计入）' : '')
  )
}
async function decide(mode: 'ignore' | 'accept' | 'link', target?: string) {
  const item = candidate.value,
    row = props.row
  if (!item || !data.value || hub.busy) return
  if (
    row.updatedAt !== hub.detail?.updatedAt ||
    hub.data.revision !== data.value.revision ||
    hub.looking
  )
    return
  if (mode === 'link' && row.cost != null) {
    const match = item.matches.find((x) => x.id === target)
    if (
      match &&
      match.cost != null &&
      !confirm(
        '当前记录 ' +
          bookLabel(row) +
          '\n关联记录 ' +
          bookLabel(match) +
          '\n' +
          ((row.flow ?? 'expense') === match.flow
            ? '关联后' +
              flowNames[match.flow] +
              '合计 ' +
              money((row.booked === false ? 0 : row.cost) + (match.booked === false ? 0 : match.cost))
            : '关联后仍分别统计各自的收支') +
          '。若为同一笔，请在待处理中选择只计一次。'
      )
    )
      return
  }
  if (
    mode === 'accept' &&
    item.amounts &&
    item.amounts.length > 1 &&
    !confirm('单笔确认只保存所选金额。需要记录多笔时，请取消并使用「逐笔确认付款与退款」。')
  )
    return
  const changes: { reviewed: object; entries?: Entry[]; links?: string[][] } = {
    reviewed: { record: row.id, file: item.file, page: item.page, token: item.token, part: item.part },
  }
  if (mode === 'accept') {
    const at = new Date().toISOString()
    const updated: Entry = { ...row, metadata: { ...row.metadata }, updatedAt: at }
    if (item.parts > 1) {
      Object.assign(updated, {
        id: uid(),
        partOf: row.id,
        context: row.context ? { cards: row.context.cards, facts: [] } : undefined,
        booked: true,
        organized: true,
        title: ((item.merchant || '交易') + ' · ' + item.order).slice(0, 255),
        text: '凭证 ' + item.name + ' · 第 ' + item.page + ' 页 · 订单号 ' + item.order,
        metadata: {},
        cost: null,
        km: null,
        files: [],
        favorite: false,
        createdAt: at,
      })
      changes.links = [[row.id, updated.id]]
    }
    if (item.date && useDate.value) updated.date = item.date
    if (item.merchant && !updated.metadata['商家']) updated.metadata['商家'] = item.merchant
    if (item.order && !updated.metadata['订单号']) updated.metadata['订单号'] = item.order
    if (item.quote != null && !updated.metadata['报价']) updated.metadata['报价'] = money(item.quote)
    if (updated.cost == null && selected.value) {
      if (item.matches.length && !confirm('发现相同原件或单号。确定将这笔金额作为独立交易保存？')) return
      updated.cost = selected.value.amount
      updated.flow = selected.value.flow
    }
    changes.entries = [updated]
  }
  if (mode === 'link' && target) changes.links = [[row.id, target]]
  if (await hub.commit(changes))
    hub.toast(
      mode === 'link' ? '已关联，未新增金额' : mode === 'accept' ? '已保存确认的字段' : '已忽略本页建议'
    )
  else issue.value = hub.message
}
async function unlink(other: string) {
  if (!confirm('解除凭证关联？两条记录都会保留。')) return
  if (
    await hub.write((revision) =>
      send('resolve', 'POST', { revision, keep: props.row.id, other, mode: 'unlink' })
    )
  )
    hub.toast('已解除关联')
}
</script>
<template>
  <div v-if="data?.pending" class="sg-note" aria-live="polite">正在处理附件，原件已保存。</div>
  <section class="sg-box review" v-if="candidate">
    <div class="sg-flex">
      <strong class="sg-grow">待确认信息</strong
      ><button class="sg-link" @click="preview">查看第 {{ candidate.page }} 页</button>
    </div>
    <div class="sg-clip sg-muted">{{ candidate.name }} · {{ data?.items.length }} 项待确认</div>
    <p v-if="candidate.parts > 1" class="sg-note">
      本页第 {{ candidate.part + 1 }} / {{ candidate.parts }} 笔 · 确认后单独保存并关联原件。{{
        row.cost != null ? '原记录已有金额，请核对是否重复。' : ''
      }}
    </p>
    <p v-if="candidate.merchant">商家　{{ candidate.merchant }}</p>
    <p v-if="candidate.order">订单号　{{ candidate.order }}</p>
    <p v-if="candidate.quote != null">报价　{{ money(candidate.quote) }}（不计入支出）</p>
    <label v-if="candidate.date"
      ><input type="checkbox" v-model="useDate" /> 将日期改为 {{ candidate.date }}</label
    >
    <Ledger
      :row="row"
      :candidate="candidate"
      :key="candidate.file + '-' + candidate.page + '-' + candidate.part"
      v-if="candidate.amounts && (candidate.amounts.length > 1 || row.cost != null)"
    />
    <template v-if="candidate.amounts">
      <label v-if="row.cost == null || candidate.parts > 1" class="sg-label"
        >采用金额<select class="sg-field" v-model="pick">
          <option :value="-1">不填金额</option>
          <option v-for="(a, i) in candidate.amounts" :value="i" :key="i">
            {{ a.label }} · {{ money(a.amount) }} · {{ flowNames[a.flow] }}
          </option>
        </select></label
      >
      <div v-else class="sg-note">已有金额 {{ money(row.cost) }}，保持不变。</div>
    </template>
    <div v-if="candidate.matches.length">
      <strong>可能是同一笔交易</strong>
      <div v-for="m in candidate.matches" :key="m.id" class="pair">
        <span
          >{{ m.reason }} · {{ m.date }} · {{ m.title }} {{ m.cost == null ? '' : money(m.cost) }}</span
        >
        <button class="sg-link" :disabled="hub.busy || hub.looking" @click="decide('link', m.id)">
          关联此记录
        </button>
      </div>
      <small>关联保留已有金额。若双方均已入账，请到待处理核对是否只计一次。</small>
    </div>
    <small>仅补充空白字段。可在编辑记录时调整。</small>
    <div class="sg-foot">
      <button class="sg-link" :disabled="hub.busy || hub.looking" @click="decide('ignore')">
        {{ candidate.parts > 1 ? '忽略此笔' : '忽略本页' }}</button><button
        class="sg-primary"
        :disabled="hub.busy || hub.looking"
        @click="decide('accept')"
      >
        {{ candidate.matches.length ? '分别保留并确认' : '确认保存' }}
      </button>
    </div>
  </section>
  <div v-for="m in data?.links" :key="m.id" class="sg-flex">
    <button class="sg-source sg-grow" @click="hub.inspect = m.id">
      关联凭证 · {{ m.title }} · {{ m.date }}</button
    ><button class="sg-link shrink-0" :disabled="hub.busy" @click="unlink(m.id)">解除关联</button>
  </div>
  <div v-if="issue" class="sg-note" role="alert">{{ issue }}</div>
</template>
<style scoped>
.review {
  margin-top: 14px;
  display: grid;
  gap: 9px;
  overflow-wrap: anywhere;
  font-size: 14px;
  grid-template-columns: minmax(0, 1fr);
}
.pair {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 0;
}
.pair span {
  flex: 1;
}
.review .sg-foot {
  margin: 4px 0 0;
  flex-wrap: wrap;
}
</style>
