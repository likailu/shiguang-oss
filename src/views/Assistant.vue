<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  CalendarDays,
  RefreshCw,
  ArrowRight,
  ChevronRight,
  MessageSquareText,
  ArrowLeft,
  Plus,
  History,
  Trash2,
} from 'lucide-vue-next'
import { useHub } from '../store'
import { dateLabel, day, clock, sum, money, quantity, themeColor } from '../data/utils'
import { examples, prompts } from '../data/assistant'
import { repository } from '../data/repository'
import { answerThread, type Round } from '../data/answers'
import type { Conversation } from '../data/types'
import Composer from '../components/Composer.vue'
import Glyph from '../components/Glyph.vue'
import RecordRow from '../components/RecordRow.vue'
const hub = useHub(),
  route = useRoute(),
  router = useRouter()
const now = new Date(),
  h = now.getHours()
const hello = h < 6 ? '夜深了' : h < 11 ? '早上好' : h < 14 ? '中午好' : h < 18 ? '下午好' : '晚上好'
const date =
  now.getFullYear() +
  ' 年 ' +
  (now.getMonth() + 1) +
  ' 月 ' +
  now.getDate() +
  ' 日　星期' +
  '日一二三四五六'[now.getDay()]
const thread = ref<Conversation>(),
  rounds = ref<Round[]>([]),
  expanded = ref(false),
  loading = ref(false),
  page = ref(1),
  past = ref<Conversation[]>([])
const failed = ref(false)
watch(
  [() => route.params.id, () => hub.data?.revision, page, expanded],
  async ([id, rev, n], _, cleanup) => {
    if (!rev || route.name === 'home') return
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    loading.value = true
    failed.value = false
    try {
      if (route.name === 'history') {
        const res = await repository.history(n, ctrl.signal)
        if (!ctrl.signal.aborted) {
          past.value = res.chats
          if (!res.chats.length && n > 1) page.value--
        }
      } else if (id) {
        const data = await repository.thread(String(id), ctrl.signal)
        const answers = await answerThread(
          data,
          hub.data,
          hub.previewOnly ? 'sample' : 'personal',
          expanded.value,
          ctrl.signal
        )
        if (!ctrl.signal.aborted) {
          thread.value = data
          rounds.value = answers
        }
      }
    } catch {
      if (!ctrl.signal.aborted) failed.value = true
    } finally {
      if (!ctrl.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)
const group = ref(0),
  recent = ref(route.name === 'home')
const shown = computed(() =>
  hub.recordMode
    ? examples.map((s, i) => [s, ['coffee', 'run', 'home'][i]])
    : prompts.slice(group.value * 3, group.value * 3 + 3)
)
const history = computed(() => (route.name === 'history' ? past.value : hub.data.chats.slice(0, 5)))
function last(c: Conversation) {
  const d = new Date(c.questions.at(-1)!.at)
  return dateLabel(day(0, d)) + ' ' + clock(d)
}
async function ask(text: string) {
  if (hub.recordMode && route.name === 'home') {
    hub.composerText = text
    hub.create(text)
    return
  }
  const id = await hub.ask(text, thread.value?.id)
  if (!id) return
  hub.composerText = ''
  hub.recordMode = false
  expanded.value = false
  await router.push('/chat/' + id)
  await nextTick()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
async function citation(ref: import('../data/repository').SourceRef) {
  if (ref.file) {
    try {
      const entry = (await repository.detail(ref.record)).entry
      const file = entry.files.find((f) => f.id === ref.file)
      if (file) {
        hub.preview = { ...file, page: ref.page }
        return
      }
    } catch {
      hub.toast('原件暂时不可用')
      return
    }
  }
  hub.inspect = ref.record
}
function inspectGroup(round: Round, start: string, end: string) {
  const p = round.params!
  router.push({
    name: 'library',
    query: {
      start,
      end,
      metric: p.get('metric') ?? 'count',
      q: p.get('q') || undefined,
      category: p.get('category') || undefined,
      scope: p.get('scope') || undefined,
    },
  })
}
function breakdown(r: Round) {
  return hub.data.categories
    .map((c) => ({
      c,
      v:
        r.result.sums?.[c.id] ??
        sum(
          r.records.filter((x) => x.categoryId === c.id),
          'cost'
        ),
    }))
    .filter((p) => p.v > 0)
}
async function remove(c: Conversation) {
  if (confirm('确定删除这段对话吗？关联的记录会保留。')) await hub.commit({ removeChat: c.id })
}
function home() {
  hub.recordMode = false
  hub.composerText = ''
  router.push('/')
}
watch(
  () => hub.data?.counts.total,
  () => {
    if (route.name === 'home') recent.value = true
  }
)
</script>
<template>
  <template v-if="route.name === 'home'">
    <div class="sg-hero">
      <div class="sg-date"><CalendarDays />{{ date }}</div>
      <h1 class="sg-clip">
        {{ hello }}，<b>{{ hub.data.prefs.name }}</b>
      </h1>
    </div>
    <Composer />
    <div v-if="hub.data.prefs.suggestions" class="sg-chips">
      <button
        v-for="[text, icon] in shown"
        :key="text"
        class="sg-chip"
        :style="themeColor(hub.category(icon))"
        @click="ask(text)"
      >
        <Glyph :name="icon" />{{ text }}
      </button>
      <button
        v-if="!hub.recordMode"
        class="sg-ico"
        aria-label="换一批问题"
        title="换一批问题"
        @click="group = (group + 1) % 3"
      >
        <RefreshCw />
      </button>
    </div>
    <div class="sg-section">
      <div class="sg-tabs">
        <button class="sg-tab" :aria-pressed="recent" @click="recent = true">最近记录</button>
        <button class="sg-tab" :aria-pressed="!recent" @click="recent = false">历史对话</button>
      </div>
      <button class="sg-link" @click="router.push(recent ? '/library' : '/history')">
        查看全部<ArrowRight />
      </button>
    </div>
    <div v-if="recent">
      <RecordRow v-for="r in hub.entries.slice(0, 5)" :row="r" :key="r.id" />
      <div v-if="!hub.entries.length" class="sg-empty">
        这里还没有记录<br /><button class="sg-link" @click="hub.create()">
          写下第一条记录<ArrowRight />
        </button>
      </div>
    </div>
  </template>
  <div v-else class="sg-head">
    <button class="sg-ico" aria-label="返回首页" @click="router.push('/')"><ArrowLeft /></button>
    <h1 class="sg-grow">{{ route.name === 'history' ? '历史对话' : '智能助手' }}</h1>
    <button class="sg-secondary" @click="home"><Plus />新对话</button>
  </div>
  <template v-if="route.name === 'chat'">
    <div v-if="thread && thread.id === route.params.id && !failed" class="sg-chat" aria-live="polite">
      <button v-if="thread.questions.length > 1" class="sg-link" @click="expanded = !expanded">
        <History />{{ expanded ? '收起上文' : '查看前 ' + (thread.questions.length - 1) + ' 轮对话' }}
      </button>
      <template v-for="(turn, i) in rounds" :key="i">
        <template v-if="expanded || i === rounds.length - 1">
          <div class="sg-q">{{ turn.question.text }}</div>
          <div class="sg-a">
            <img class="sg-mark" src="/shiguang.svg" alt="" />
            <div class="sg-grow">
              <h2>
                拾光助手<small>{{
                  hub.previewOnly ? '示例预览 · 根据示例记录计算' : '本地检索 · 根据个人记录计算'
                }}</small>
              </h2>
              <div class="sg-answer" style="white-space: pre-line">{{ turn.answer }}</div>
              <div v-if="turn.card || turn.choices?.length" class="tags-block my-2">
                <button v-if="turn.card" class="pill" @click="router.push('/dossiers/' + turn.card)">
                  查看档案
                </button>
                <button
                  class="pill"
                  v-for="choice in turn.choices"
                  :key="choice.id"
                  @click="router.push('/dossiers/' + choice.id)"
                >
                  {{ choice.kind }} · {{ choice.name }} {{ choice.date }}
                </button>
              </div>
              <div class="tags-block" v-if="turn.refs?.length">
                <button
                  class="sg-link sg-clip max-w-full"
                  v-for="(ref, n) in turn.refs"
                  :key="n"
                  @click="citation(ref)"
                >
                  {{ ref.label }}{{ ref.file ? ' · 第 ' + ref.page + ' 页' : '' }} ↗
                </button>
              </div>
              <div v-if="turn.groups?.length" class="sg-box">
                <button
                  v-for="g in turn.groups"
                  :key="g.start"
                  class="sg-source"
                  @click="inspectGroup(turn, g.start, g.end)"
                >
                  <span class="sg-grow">{{ g.start }} 至 {{ g.end }}</span
                  ><strong>{{ g.label }}</strong
                  ><ChevronRight />
                </button>
              </div>
              <div v-if="turn.metric" class="sg-box">
                <div class="sg-metrics">
                  <div class="sg-money">
                    {{ quantity(turn.metric, turn.amount ?? sum(turn.records, turn.metric)) }}
                  </div>
                  <small>{{ turn.metric === 'cost' ? '累计支出' : '累计里程' }}</small>
                </div>
                <template v-if="turn.metric === 'cost' && sum(turn.records, 'cost')">
                  <div class="sg-split">
                    <span
                      v-for="{ c, v } in breakdown(turn)"
                      :key="c.id"
                      :style="{ ...themeColor(c), background: 'var(--tone)', flex: v }"
                    />
                  </div>
                  <div class="sg-parts">
                    <span v-for="{ c, v } in breakdown(turn)" :key="c.id" :style="themeColor(c)"
                      ><i class="sg-dot" />{{ c.name }}　{{ money(v) }}</span
                    >
                  </div>
                </template>
              </div>
              <template v-if="turn.records.length">
                <div class="sg-source-title">
                  参考记录 · {{ turn.records.length
                  }}{{ turn.result.total > turn.result.entries.length ? ' / ' + turn.result.total : '' }}
                </div>
                <div class="sg-sources">
                  <RecordRow
                    v-for="r in turn.records"
                    :key="r.id"
                    :row="r"
                    short
                    :hit="turn.result.hits?.[r.id]"
                    :terms="turn.result.terms"
                  />
                </div>
              </template>
              <div v-if="turn.next.length && i === rounds.length - 1" class="sg-chips">
                <button class="sg-chip" v-for="s in turn.next" :key="s" @click="ask(s)">
                  <MessageSquareText />{{ s }}
                </button>
              </div>
            </div>
          </div>
        </template>
      </template>
    </div>
    <div v-else class="sg-empty">
      {{ loading ? '正在检索记录…' : failed ? '对话暂时无法加载' : '这段对话已删除' }}
    </div>
    <Composer :thread="thread?.id" />
  </template>
  <template v-else-if="!recent">
    <div v-for="c in history" :key="c.id" class="sg-row">
      <button class="sg-record" @click="router.push('/chat/' + c.id)">
        <span class="sg-tile" :style="themeColor(hub.category('home'))"><MessageSquareText /></span>
        <span class="sg-grow"
          ><span class="sg-title sg-clip">{{ c.questions[0].text }}</span
          ><span class="sg-preview sg-clip"
            >{{ c.questions.length }} 轮对话 · {{ c.sample ? '示例' : '已保存' }}</span
          ></span
        >
        <span class="sg-time">{{ last(c) }}</span><ChevronRight />
      </button>
      <button class="sg-ico" aria-label="删除对话" @click="remove(c)"><Trash2 /></button>
    </div>
    <div v-if="!history.length" class="sg-empty">
      {{ loading ? '正在加载…' : failed ? '对话暂时无法加载' : '提问后，对话就会出现在这里。' }}
    </div>
    <div v-if="route.name === 'history' && hub.data.counts.chats > 20" class="sg-foot">
      <button class="sg-secondary" :disabled="page === 1" @click="page--">上一页</button
      ><span class="sg-grow" /><small>{{ page }} / {{ Math.ceil(hub.data.counts.chats / 20) }}</small
      ><button class="sg-secondary" :disabled="page * 20 >= hub.data.counts.chats" @click="page++">
        下一页
      </button>
    </div>
  </template>
</template>
