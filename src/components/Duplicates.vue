<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Entry } from '../data/types'
import { get, send } from '../data/repository'
import { money, flowNames } from '../data/utils'
import { useHub } from '../store'
interface Pair {
  left: Entry
  right: Entry
  reasons: string[]
}
const hub = useHub(),
  pairs = ref<Pair[]>([]),
  loading = ref(true),
  issue = ref(''),
  page = ref(1),
  total = ref(0)
let revision = 0
const pending = ref<string[]>([])
function defer(pair: Pair) {
  pending.value.push(pair.left.id + ':' + pair.right.id)
  hub.toast('原有金额保留。下次进入仍会提示核对')
}
watch(
  [() => hub.data.revision, page],
  async (_, __, cleanup) => {
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    issue.value = ''
    loading.value = true
    try {
      const result = await get<{ revision: number; groups: Pair[]; total: number }>(
        'duplicates?page=' + page.value,
        ctrl.signal
      )
      if (!ctrl.signal.aborted) {
        revision = result.revision
        pairs.value = result.groups
        total.value = result.total
        page.value = Math.min(page.value, Math.max(1, Math.ceil(result.total / 8)))
      }
    } catch (e) {
      if (!ctrl.signal.aborted) issue.value = (e as Error).message
    } finally {
      if (!ctrl.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)
async function book(pair: Pair, keep?: Entry) {
  const one = keep ?? pair.left,
    other = one.id === pair.left.id ? pair.right : pair.left
  const text = keep
    ? '仅计入「' + one.title + '」' + money(one.cost!) + '，另一条仅作凭证。'
    : '两笔独立入账，保留各自的收支方向。'
  if (!confirm(text + '两份原件都会保留。继续吗？')) return
  if (
    await hub.write(() =>
      send('resolve', 'POST', { keep: one.id, other: other.id, mode: keep ? 'once' : 'both', revision })
    )
  )
    hub.toast('记账方式已更新，可在最近操作中撤销')
}
async function resolve(pair: Pair, primary?: Entry) {
  const other = primary === pair.left ? pair.right : pair.left
  if (
    primary &&
    !confirm(
      '以「' +
        primary.title +
        '」为准，仅保留它的金额、日期、分类和同名字段。合并正文、附件和标签，将「' +
        other.title +
        '」移到回收站。继续吗？'
    )
  )
    return
  if (
    await hub.write(() =>
      send('resolve', 'POST', {
        revision,
        keep: primary?.id ?? pair.right.id,
        other: other.id,
        mode: primary ? 'merge' : 'ignore',
      })
    )
  )
    hub.toast(primary ? '已合并，可在最近操作中撤销' : '已忽略这对记录')
}
</script>
<template>
  <p v-if="loading" class="sg-note">正在检查个人记录…</p>
  <p v-else-if="issue" role="alert">{{ issue }}</p>
  <p v-else-if="!pairs.length" class="sg-note">未发现待处理的重复记录</p>
  <template v-else>
    <p class="sg-note">共 {{ total }} 对。相同单号或原件仅供参考，请核对金额和日期后再合并。</p>
    <section v-for="pair in pairs" :key="pair.left.id + '-' + pair.right.id" class="sg-box mt-3">
      <div class="sg-flex flex-wrap">
        <strong class="sg-grow">{{ pair.reasons.join(' · ') }}</strong><button
          class="sg-link"
          :disabled="hub.busy"
          @click="resolve(pair)"
        >
          忽略这对
        </button>
      </div>
      <div v-if="pending.includes(pair.left.id + ':' + pair.right.id)" class="sg-note">
        已保留原金额，稍后核对。<button
          class="sg-link"
          @click="pending = pending.filter((id) => id !== pair.left.id + ':' + pair.right.id)"
        >
          继续核对
        </button>
      </div>
      <template v-else>
        <div v-if="pair.left.cost != null && pair.right.cost != null" class="sg-note">
          {{
            (pair.left.flow ?? 'expense') === (pair.right.flow ?? 'expense')
              ? '分别计入共 ' + money(pair.left.cost + pair.right.cost)
              : '收支方向不同，请核对后分别确认'
          }}　
          <button class="sg-link" :disabled="hub.busy" @click="book(pair)">确实是两笔</button>
          　<button class="sg-link" :disabled="hub.busy" @click="defer(pair)">暂不决定</button>
        </div>
        <div class="compare">
          <div v-for="r in [pair.left, pair.right]" :key="r.id">
            <button class="sg-link" @click="hub.inspect = r.id">{{ r.title }}</button>
            <small
              >{{ r.date }} · {{ hub.category(r.categoryId).name }} · {{ r.files.length }} 个附件</small
            >
            <strong>{{
              r.cost == null ? '未填金额' : flowNames[r.flow ?? 'expense'] + ' ' + money(r.cost)
            }}</strong>
            <p class="sg-clip">{{ r.text || r.files[0]?.name }}</p>
            <button
              v-if="pair.left.cost != null && pair.right.cost != null"
              class="sg-link"
              :disabled="hub.busy"
              @click="book(pair, r)"
            >
              只计这笔 {{ money(r.cost!) }}
            </button>
            <button class="sg-secondary" :disabled="hub.busy" @click="resolve(pair, r)">
              以此条为准合并
            </button>
          </div>
        </div>
      </template>
    </section>
    <div v-if="total > 8" class="sg-foot">
      <button class="sg-link" :disabled="page === 1" @click="page--">上一页</button
      ><span class="sg-grow" />{{ page }} / {{ Math.ceil(total / 8)
      }}<button class="sg-link" :disabled="page * 8 >= total" @click="page++">下一页</button>
    </div>
  </template>
</template>
<style scoped>
.compare {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(185px, 100%), 1fr));
  gap: 14px;
  margin-top: 12px;
}
.compare > div {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: start;
  gap: 7px;
  font-size: 14px;
}
.compare .sg-link {
  white-space: normal;
  word-break: break-all;
  text-align: left;
}
.compare p {
  max-width: 100%;
}
</style>
