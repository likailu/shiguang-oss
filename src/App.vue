<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Inbox,
  PanelLeft,
  Search,
  NotebookPen,
  Menu,
  Settings,
  Sparkles,
  Database,
  BookOpen,
  History,
  Star,
  FolderOpen,
  ChartNoAxesCombined,
  Plus,
  X,
} from 'lucide-vue-next'
import { useHub } from './store'
import { themeColor } from './data/utils'
import { paint } from './landscape'
import ScopePanel from './components/ScopePanel.vue'
import EntryPanel from './components/EntryPanel.vue'
import Auth from './components/Auth.vue'
import { uploads } from './data/files'
import { drafts } from './data/drafts'
import GlobalSearch from './components/GlobalSearch.vue'
import LocalTools from './components/LocalTools.vue'
import Preview from './components/Preview.vue'
const hub = useHub(),
  route = useRoute(),
  router = useRouter()
const nav = [
  { id: 'home', name: '智能助手', icon: Sparkles },
  { id: 'library', name: '数据中心', icon: Database },
  { id: 'dossiers', name: '档案与事件', icon: BookOpen },
  { id: 'inbox', name: '待处理', icon: Inbox },
  { id: 'timeline', name: '时间轴', icon: History },
  { id: 'stars', name: '我的收藏', icon: Star },
  { id: 'files', name: '文件管理', icon: FolderOpen },
  { id: 'insights', name: '数据分析', icon: ChartNoAxesCombined },
]
const active = computed(() => (['chat', 'history'].includes(String(route.name)) ? 'home' : route.name))
const prefs = computed(() => hub.data?.prefs)
const menu = ref(false),
  landscape = ref<HTMLCanvasElement>()
const system = matchMedia('(prefers-color-scheme: dark)'),
  night = ref(system.matches)
const themeChanged = () => (night.value = system.matches)
const draw = () => {
  if (landscape.value) paint(landscape.value, hub.dark)
}
const observer = new ResizeObserver(draw)
watch(landscape, (el) => {
  observer.disconnect()
  if (el) {
    observer.observe(el)
    draw()
  }
})
watchEffect(() => {
  hub.dark = !prefs.value || prefs.value.theme === 'system' ? night.value : prefs.value?.theme === 'dark'
  document.documentElement.style.colorScheme = hub.dark ? 'dark' : 'light'
})
watch(() => hub.dark, draw)
watch(
  () => route.fullPath,
  () => {
    menu.value = false
    hub.inspect = ''
    hub.editor = null
    hub.preview = undefined
    hub.pending = []
    hub.dirty = false
  }
)
function go(name: string, category?: string) {
  menu.value = false
  router.push({ name, query: category ? { category } : {} })
}
function toggle() {
  if (innerWidth <= 680) menu.value = !menu.value
  else
    hub.update((s) => {
      s.prefs.compact = !s.prefs.compact
    })
}
function openSearch() {
  menu.value = false
  hub.showSearch = true
}
function isOpen() {
  return (
    !hub.data ||
    hub.editor ||
    hub.inspect ||
    hub.batch.length ||
    hub.showDrafts ||
    hub.showSearch ||
    hub.preview
  )
}
const closeMenu = (e: KeyboardEvent) => {
  if (e.key === 'Escape') menu.value = false
  if (e.isComposing || isOpen()) return
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    openSearch()
  } else if (e.altKey && e.code === 'KeyN') {
    e.preventDefault()
    menu.value = false
    hub.create()
  }
}
function paste(e: ClipboardEvent) {
  if (isOpen() || !e.clipboardData?.files.length) return
  e.preventDefault()
  try {
    const files = uploads(e.clipboardData.files)
    if (files.length > 1) hub.batch = files
    else hub.create(hub.composerText, '', files)
  } catch (err) {
    hub.toast((err as Error).message)
  }
}
function beforeLeave(e: BeforeUnloadEvent) {
  if (hub.dirty || hub.busy) {
    e.preventDefault()
    e.returnValue = ''
  }
}
const guard = router.beforeEach(async () => {
  if (!hub.editor) return
  if (hub.busy) return false
  if (hub.dirty) {
    if (!confirm('有未保存的内容，保留草稿后离开？')) return false
    try {
      await drafts.put(hub.editor, hub.pending)
      await hub.countDrafts()
    } catch {
      hub.toast('草稿无法保存')
      return false
    }
  }
})
const resize = () => {
  if (innerWidth > 680) menu.value = false
}
onMounted(() => {
  hub.init()
  window.addEventListener('paste', paste)
  window.addEventListener('beforeunload', beforeLeave)
  system.addEventListener('change', themeChanged)
  window.addEventListener('keydown', closeMenu)
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => {
  guard()
  window.removeEventListener('paste', paste)
  window.removeEventListener('beforeunload', beforeLeave)
  observer.disconnect()
  system.removeEventListener('change', themeChanged)
  window.removeEventListener('keydown', closeMenu)
  window.removeEventListener('resize', resize)
})
function openDrafts() {
  menu.value = false
  hub.showDrafts = true
}
function openCategories() {
  menu.value = false
  router.push('/settings/categories')
}
</script>

<template>
  <div v-if="hub.data" class="sg-shell" :class="{ compact: prefs.compact, menu }">
    <aside aria-label="个人空间导航">
      <div class="sg-brand">
        <span class="sg-mark"><img src="/shiguang.svg" alt="" /></span><span>拾光</span>
        <button class="sg-ico" :aria-label="prefs.compact ? '展开导航' : '收起导航'" @click="toggle">
          <X v-if="menu" /><PanelLeft v-else />
        </button>
      </div>
      <nav class="sg-nav">
        <button
          class="sg-item"
          aria-label="全局搜索"
          title="全局搜索 · ⌘ K / Ctrl K"
          @click="openSearch"
        >
          <Search /><span class="sg-grow">搜索</span><span class="sg-num">⌘ K</span>
        </button>
        <button v-if="hub.drafted" class="sg-item" aria-label="草稿箱" @click="openDrafts">
          <NotebookPen /><span class="sg-grow">草稿箱</span><span class="sg-num">{{ hub.drafted }}</span>
        </button>
        <button
          v-for="item in nav"
          :key="item.id"
          class="sg-item"
          :aria-label="item.name"
          :title="item.name"
          :aria-current="
            active === item.id && !(route.name === 'library' && route.query.category)
              ? 'page'
              : undefined
          "
          @click="go(item.id)"
        >
          <component :is="item.icon" /><span>{{ item.name }}</span>
        </button>
        <ScopePanel @close="menu = false" />
      </nav>
      <nav class="sg-subnav">
        <div class="sg-caption flex items-center justify-between">
          分类浏览
          <button
            class="sg-ico"
            aria-label="管理分类和标签"
            title="管理分类和标签"
            @click="openCategories"
          >
            <Plus />
          </button>
        </div>
        <button
          v-for="c in hub.data.categories"
          :key="c.id"
          class="sg-item"
          :style="themeColor(c)"
          :aria-current="route.query.category === c.id ? 'page' : undefined"
          @click="go('library', c.id)"
        >
          <i class="sg-dot" /><span class="sg-clip">{{ c.name }}</span
          ><span class="sg-num">{{ hub.data.counts.categories[c.id] ?? 0 }}</span>
        </button>
      </nav>
      <div class="sg-account">
        <button
          class="sg-profile"
          aria-label="个人空间设置"
          title="个人空间设置"
          @click="go('settings')"
        >
          <span class="sg-avatar">{{ Array.from(prefs.name)[0]?.toUpperCase() }}</span>
          <span class="sg-grow"
            ><strong class="sg-clip">{{ prefs.name }}</strong
            ><small>个人空间</small></span
          ><Settings />
        </button>
      </div>
    </aside>
    <button v-if="menu" class="sg-shroud" aria-label="关闭导航" @click="menu = false" />
    <main :inert="menu">
      <div class="sg-mobile">
        <button class="sg-ico" aria-label="打开导航" @click="menu = true"><Menu /></button
        ><img src="/shiguang.svg" alt="" class="sg-mark" />拾光
      </div>
      <canvas v-if="route.name === 'home' && prefs.art" ref="landscape" aria-hidden="true" />
      <div class="sg-body">
        <RouterView :key="String(route.name) + hub.data.access.area + hub.data.access.unlocked" />
      </div>
    </main>
    <GlobalSearch v-if="hub.showSearch" />
    <LocalTools v-if="hub.showDrafts || hub.batch.length" />
    <EntryPanel v-if="hub.editor || hub.inspect" />
    <Preview v-if="hub.preview" :key="hub.preview.id" />
    <div role="status" class="sg-feedback">{{ hub.message }}</div>
  </div>
  <Auth
    v-else-if="hub.auth && !hub.auth.authenticated && !hub.failed"
    :setup="!hub.auth.initialized"
    :token-required="hub.auth.tokenRequired"
  />
  <div v-else class="sg-empty">
    {{ hub.failed ? hub.error : '正在打开拾光…' }}
    <button v-if="hub.failed" class="sg-secondary" @click="hub.init">重试</button>
  </div>
</template>
