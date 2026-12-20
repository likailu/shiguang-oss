<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { BarChart } from 'echarts/charts'
import { CanvasRenderer } from 'echarts/renderers'
import { repository, type Statistics, type Page } from '../data/repository'
import { useHub } from '../store'
import { bounds, calendar, groupDays, specialPeriods, comparePeriod } from '../data/periods'
import { quantity, dateLabel, themeColor } from '../data/utils'
import type { ChartMetric } from '../data/types'
import RecordRow from '../components/RecordRow.vue'
use([GridComponent, TooltipComponent, BarChart, CanvasRenderer])
const hub = useHub()
const metric = ref<ChartMetric>('cost'),
  period = ref('30'),
  grouping = ref('day'),
  comparison = ref(''),
  host = ref<HTMLDivElement>(),
  focus = ref(''),
  category = ref('')
const options = {
  cost: '支出',
  net: '净支出',
  income: '收入',
  refund: '退款',
  transfer: '转账',
  pending: '待确认',
  km: '跑步',
  count: '记录',
}
const scope = computed(() => (hub.previewOnly ? 'sample' : 'personal'))
const failed = ref(false)
const dates = computed(() => {
  const r = bounds(period.value)
  return calendar(r.start, r.end)
})
const prior = ref<Statistics>()
const series = computed(() => groupDays(dates.value, stats.value?.days ?? {}, grouping.value))
const previous = computed(() =>
  comparePeriod(dates.value[0], dates.value.at(-1)!, comparison.value === 'year')
)
const stats = ref<Statistics>()
watch(
  [dates, metric, () => hub.data?.revision, scope, comparison],
  async ([days, key, revision], _, cleanup) => {
    failed.value = false
    stats.value = undefined
    prior.value = undefined
    if (!revision) return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    try {
      const result = await repository.statistics(
        key,
        days[0],
        days[days.length - 1],
        controller.signal,
        scope.value
      )
      if (controller.signal.aborted) return
      if (result.revision === revision) stats.value = result
      else if (result.revision > revision) await hub.refresh()
      if (comparison.value && !controller.signal.aborted) {
        const prev = await repository.statistics(
          key,
          previous.value.start,
          previous.value.end,
          controller.signal,
          scope.value
        )
        if (!controller.signal.aborted && prev.revision === revision) prior.value = prev
      }
    } catch {
      if (!controller.signal.aborted && hub.data) failed.value = true
    }
  },
  { immediate: true }
)
const detail = ref<Page>(),
  page = ref(1)
const groups = computed(() =>
  hub.data.categories
    .map((c) => ({ c, v: stats.value?.categories[c.id] ?? 0 }))
    .filter((g) => g.v !== 0)
    .sort((a, b) => b.v - a.v)
)
const amount = computed(() => stats.value?.total ?? 0)
const total = computed(() => stats.value?.count ?? 0)
const source = computed(() => detail.value?.entries ?? [])
watch([dates, metric, focus, category, scope], () => (page.value = 1))
watch(
  [dates, metric, focus, category, scope, page, () => hub.data?.revision],
  async ([ds, m, d, cat, sc, n, rev], _, cleanup) => {
    if (!rev) return
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    const params = new URLSearchParams({
      metric: m,
      scope: sc,
      start: d || ds[0],
      end: d ? (series.value.find((x) => x.start === d)?.end ?? d) : ds.at(-1)!,
      category: cat,
      size: '20',
      page: String(n),
    })
    try {
      const res = await repository.search(params, ctrl.signal)
      if (ctrl.signal.aborted) return
      if (res.revision === rev) {
        detail.value = res
        if (!res.entries.length && n > 1) page.value--
      }
    } catch {
      if (!ctrl.signal.aborted) hub.toast('明细加载失败')
    }
  },
  { immediate: true }
)
let chart: ECharts
function setDay(d: string) {
  focus.value = focus.value === d ? '' : d
  category.value = ''
}
function paint() {
  if (!chart) return
  const color = hub.dark ? '#85d6b6' : '#14775e'
  const vals = series.value.map((x) => x.value)
  chart.setOption(
    {
      animationDuration: 250,
      grid: { left: 10, right: 14, bottom: 10, top: 12, containLabel: true },
      tooltip: {
        trigger: 'axis',
        renderMode: 'richText',
        valueFormatter: (v: number) => quantity(metric.value, v),
      },
      xAxis: {
        type: 'category',
        data: series.value.map((x) => x.start.slice(5).replace('-', '/')),
        axisTick: { show: false },
        axisLine: { show: false },
        axisLabel: { color: hub.dark ? '#a1b2ac' : '#6c7976', fontSize: 11, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        minInterval: metric.value === 'count' ? 1 : 0,
        axisLabel: { color: hub.dark ? '#a1b2ac' : '#6c7976', fontSize: 11 },
        splitLine: { lineStyle: { color: hub.dark ? '#303a3a' : '#e7ebe9' } },
      },
      series: [
        {
          name: options[metric.value],
          type: 'bar',
          barMaxWidth: 34,
          itemStyle: { borderRadius: [4, 4, 0, 0] },
          data: vals.map((value, i) => ({
            value,
            itemStyle: {
              color,
              opacity: focus.value && focus.value !== series.value[i]?.start ? 0.35 : 1,
            },
          })),
        },
      ],
    },
    true
  )
}
const resize = new ResizeObserver(() => chart?.resize())
onMounted(() => {
  chart = init(host.value!)
  resize.observe(host.value!)
  chart.on('click', (p) => setDay(series.value[p.dataIndex].start))
  paint()
})
watch([metric, period, grouping], () => {
  focus.value = ''
  category.value = ''
})
watch([stats, grouping, focus, () => hub.dark], paint, { flush: 'post' })
onBeforeUnmount(() => {
  resize.disconnect()
  chart?.dispose()
})
function filterByCategory(id: string) {
  category.value = category.value === id ? '' : id
  focus.value = ''
}
</script>
<template>
  <div class="sg-head">
    <h1 class="sg-grow">数据分析</h1>
    <select aria-label="统计时间" class="sg-field" style="width: auto" v-model="period">
      <option v-for="n in [7, 30, 90]" :value="String(n)" :key="n">最近 {{ n }} 天</option>
      <option v-for="(label, k) in specialPeriods" :value="k" :key="k">{{ label }}</option>
    </select>
  </div>
  <div class="sg-section">
    <div class="sg-tabs" style="flex-wrap: wrap; gap: 0 18px">
      <button
        v-for="(label, key) in options"
        :key="key"
        class="sg-tab"
        :aria-pressed="metric === key"
        @click="metric = key"
      >
        {{ label }}
      </button>
    </div>
  </div>
  <div v-if="hub.data.counts.samples" class="sg-muted mt-3">
    {{
      hub.previewOnly
        ? '示例预览 · 以下合计均来自示例，添加个人记录后将自动排除示例。'
        : '仅统计个人记录，已排除示例和回收站。'
    }}
  </div>
  <div class="sg-flex flex-wrap mt-3">
    <select aria-label="统计粒度" v-model="grouping">
      <option value="day">按日</option>
      <option value="week">按周</option>
      <option value="month">按月</option>
    </select>
    <select aria-label="统计对比" v-model="comparison">
      <option value="">不对比</option>
      <option value="year">同比</option>
      <option value="prev">环比</option>
    </select>
    <small v-if="prior"
      >{{ previous.start }} 至 {{ previous.end }} ·
      {{ prior.count ? quantity(metric, prior.total) : '无记录'
      }}{{
        prior.count && total && prior.total !== 0
          ? ' · 变化 ' + (((amount - prior.total) / Math.abs(prior.total)) * 100).toFixed(1) + '%'
          : ''
      }}</small
    >
  </div>
  <div v-if="failed" role="alert" class="sg-danger">统计加载失败，请刷新重试</div>
  <div class="sg-metrics mt-6">
    <span class="sg-money">{{ stats ? quantity(metric, amount) : '—' }}</span>
    <small>{{ dates[0] }} 至 {{ dates.at(-1) }} · {{ total }} 条记录</small>
  </div>
  <div
    ref="host"
    v-show="total"
    class="w-full h-56"
    role="img"
    :aria-label="
      options[metric] + { day: '按日', week: '按周', month: '按月' }[grouping] + '统计，点击柱形查看明细'
    "
  />
  <small v-if="total"
    >{{
      metric === 'net'
        ? '净支出按支出减退款计算'
        : metric === 'count'
          ? '按记录发生日期统计'
          : '仅汇总已填写数值的记录'
    }}，点击柱形或分类查看明细。</small
  >
  <div v-else class="sg-empty">当前时间范围内还没有{{ options[metric] }}记录</div>
  <div class="sg-chips">
    <button
      v-for="{ c, v } in groups"
      :key="c.id"
      class="sg-chip"
      :aria-pressed="category === c.id"
      :style="themeColor(c)"
      @click="filterByCategory(c.id)"
    >
      <i class="sg-dot" />{{ c.name }} · {{ quantity(metric, v) }}
    </button>
  </div>
  <div v-if="grouping !== 'day'" class="tags-block">
    <button
      v-for="g in series"
      :key="g.start"
      class="pill"
      :aria-pressed="g.start === focus"
      @click="setDay(g.start)"
    >
      {{ g.start.slice(5) }}～{{ g.end.slice(5) }} ·
      {{ g.value == null ? '无记录' : quantity(metric, g.value) }}
    </button>
  </div>
  <select
    v-else-if="total"
    aria-label="按日期查看明细"
    v-model="focus"
    @change="category = ''"
    class="sg-field mt-3"
    style="width: auto"
  >
    <option value="">全部日期</option>
    <option
      v-for="d in Object.keys(stats?.days ?? {})
        .sort()
        .reverse()"
      :key="d"
      :value="d"
    >
      {{ d }}
    </option>
  </select>
  <div class="sg-section pb-3">
    <strong
      >{{
        focus
          ? dateLabel(focus) +
            (grouping === 'day' ? '' : ' 至 ' + (series.find((x) => x.start === focus)?.end ?? ''))
          : category
            ? hub.category(category).name
            : '全部'
      }}明细 · {{ detail?.total ?? 0 }}</strong
    >
    <button class="sg-link" v-if="category || focus" @click="filterByCategory('')">查看全部</button>
  </div>
  <RecordRow v-for="r in source" :row="r" :key="r.id" />
  <div class="sg-foot" v-if="detail && detail.total > 20">
    <button class="sg-secondary" :disabled="page === 1" @click="page--">上一页</button
    ><span class="sg-grow" /><small>{{ page }} / {{ Math.ceil(detail.total / 20) }}</small
    ><button class="sg-secondary" :disabled="page * 20 >= detail.total" @click="page++">下一页</button>
  </div>
</template>
