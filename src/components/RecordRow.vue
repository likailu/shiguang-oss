<script setup lang="ts">
import Highlight from './Highlight.vue'
import { computed } from 'vue'
import { Star, ChevronRight, Paperclip } from 'lucide-vue-next'
import { useHub } from '../store'
import { dateLabel, day, money, themeColor, flowNames } from '../data/utils'
import type { Entry } from '../data/types'
import Glyph from './Glyph.vue'
const p = defineProps<{
  picking?: boolean
  checked?: boolean
  row: Entry
  short?: boolean
  timeline?: boolean
  terms?: string[]
  matchText?: string
  hit?: import('../data/repository').Match
}>()
const emit = defineEmits<{ toggle: [] }>()
const hub = useHub(),
  c = computed(() => hub.category(p.row.categoryId))
function open() {
  if (p.picking) return emit('toggle')
  const file = p.row.files.find((f) => f.id === p.hit?.file)
  if (file) hub.preview = { ...file, page: p.hit?.page, terms: p.terms }
  else hub.inspect = p.row.id
}
const snippet = computed(() => {
  if (p.matchText) return p.matchText
  const row = p.row
  const plain = row.text || row.files.map((f) => f.name).join('、')
  if (!p.terms?.length) return plain
  const fields = [
    plain,
    ...row.files.map((f) => '附件 · ' + f.name),
    ...row.tags.map((t) => '标签 · ' + t),
    ...Object.entries(row.metadata).map(([k, v]) => k + ' · ' + v),
  ]
  for (const text of fields) {
    const hit = p.terms.find((t) => text.toLowerCase().includes(t))
    if (hit) {
      const start = text.toLowerCase().indexOf(hit)
      return start > 22 ? '…' + text.slice(start - 15) : text
    }
  }
  return plain
})
</script>
<template>
  <button v-if="short" class="sg-source" :style="themeColor(c)" @click="open">
    <Glyph :name="row.icon || c.icon" /><span class="sg-grow sg-clip"
      >{{ row.title }}{{ hit?.file ? ' · 第 ' + hit.page + ' 页' : '' }}</span
    ><time>{{ dateLabel(row.date) }}</time>
    {{
      row.cost != null
        ? flowNames[row.flow ?? 'expense'] + ' ' + money(row.cost)
        : row.km != null
          ? row.km + ' 公里'
          : ''
    }}<ChevronRight />
  </button>
  <div v-else class="sg-row">
    <input
      v-if="picking"
      type="checkbox"
      :aria-label="'选择 ' + row.title"
      :checked="checked"
      @change="emit('toggle')"
    />
    <button class="sg-record" @click="open">
      <span class="sg-tile" :style="themeColor(c)"><Glyph :name="row.icon || c.icon" /></span>
      <span class="sg-grow"
        ><span class="sg-clip sg-title"
          ><Highlight :text="row.title" :terms="terms" />
          <small v-if="row.booked === false" class="sg-sample">仅凭证</small>
          <small v-if="row.source === '示例'" class="sg-sample">示例</small>
          <Paperclip v-if="row.files.length" style="--ic: 13px"
        /></span>
        <span class="sg-clip sg-preview">
          <template v-if="hit?.file && hit.page">第 {{ hit.page }} 页 · </template
          ><Highlight :text="snippet" :terms="terms"
        /></span>
      </span>
      <span class="sg-tag">{{ c.name }}</span>
      <span class="sg-time">{{
        timeline ? row.time : dateLabel(row.date) + (row.date >= day(1) ? ' ' + row.time : '')
      }}</span>
    </button>
    <button v-if="hit?.file && !picking" class="sg-link" @click="hub.inspect = row.id">记录</button>
    <button
      v-if="!picking"
      class="sg-ico sg-fav"
      :aria-pressed="row.favorite"
      :aria-label="(row.favorite ? '取消收藏' : '收藏') + row.title"
      @click="hub.favorite(row)"
    >
      <Star />
    </button>
  </div>
</template>
