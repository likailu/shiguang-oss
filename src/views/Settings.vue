<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus, PenLine, Trash2, X, Check } from 'lucide-vue-next'
import { useHub } from '../store'
import type { Category, Preferences } from '../data/types'
import { tokens, uid, themeColor } from '../data/utils'
import StoragePanel from '../components/StoragePanel.vue'
import VisionSettings from '../components/VisionSettings.vue'
import AccountSecurity from '../components/AccountSecurity.vue'

import { demo } from '../data/seed'
const hub = useHub(),
  route = useRoute(),
  router = useRouter()
const tabs = {
  profile: '个人设置',
  categories: '分类与标签',
  appearance: '外观',
  ai: 'AI 配置',
  data: '数据管理',
}
const tab = computed(() => String(route.params.section || 'profile'))
const name = ref('')
const editing = ref<Category | null>(null),
  fields = ref('')
const tag = ref(''),
  oldTag = ref('')
watch(
  tab,
  () => {
    name.value = hub.data.prefs.name
    editing.value = null
    tag.value = ''
    oldTag.value = ''
  },
  { immediate: true }
)
async function prefs(change: Partial<Preferences>) {
  if (await hub.update((s) => Object.assign(s.prefs, change))) hub.toast('设置已更新')
}
function begin(c?: Category) {
  editing.value = c
    ? structuredClone(c)
    : { id: uid(), name: '', fields: [], color: '#397e67', dark: '#7abfa7', icon: 'custom' }
  fields.value = editing.value.fields.join('，')
}
async function saveCat() {
  const c = editing.value!
  if (!c.name.trim() || hub.data.categories.some((x) => x.id !== c.id && x.name === c.name.trim()))
    return hub.toast('请使用不重复的分类名')
  const changed = {
    ...c,
    name: c.name.trim(),
    fields: tokens(fields.value).filter((k) => !(k in Object.prototype)),
  }
  if (
    await hub.update((s) => {
      const i = s.categories.findIndex((x) => x.id === changed.id)
      if (i < 0) s.categories.push(changed)
      else s.categories[i] = changed
    })
  ) {
    editing.value = null
    hub.toast('分类已保存')
  }
}
async function deleteCat(c: Category) {
  const fallback = hub.data.categories.find((x) => x.id !== c.id)
  if (!fallback) return hub.toast('至少保留一个分类')
  if (!confirm('删除「' + c.name + '」？已有记录会移至「' + fallback.name + '」，字段值保留。')) return
  await hub.update((s) => {
    s.categories = s.categories.filter((x) => x.id !== c.id)
    for (const r of s.entries)
      if (r.categoryId === c.id) {
        r.categoryId = fallback.id
        delete r.icon
      }
  }, true)
}
async function saveTag(remove = false) {
  const next = tag.value.trim(),
    old = oldTag.value
  if (remove && !confirm('从所有记录中移除标签「' + old + '」？')) return
  if (
    !remove &&
    (!next || tokens(next).length !== 1 || tokens(next)[0] !== next || hub.data.tags.includes(next))
  )
    return hub.toast('请输入一个不重复的标签')
  if (
    await hub.update((s) => {
      if (old) {
        const change = (tags: string[]) =>
          remove ? tags.filter((t) => t !== old) : tags.map((t) => (t === old ? next : t))
        s.tags = change(s.tags)
        s.entries.forEach((e) => (e.tags = change(e.tags)))
      } else s.tags.push(next)
    }, !!old)
  ) {
    oldTag.value = ''
    tag.value = ''
    hub.toast('标签已更新')
  }
}
const samples = computed(() => hub.data.counts.samples)
async function toggleExamples() {
  const drop = samples.value > 0
  if (
    !confirm(
      drop
        ? '示例记录将移到回收站，示例对话将删除。你的自建记录会保留。'
        : '加入 24 条示例记录和示例对话？'
    )
  )
    return
  await hub.update((s) => {
    const seed = demo()
    s.chats = s.chats.filter((c) => !c.sample)
    if (drop) {
      s.entries = s.entries.filter((e) => e.source !== '示例' || e.deletedAt)
    } else {
      for (const c of seed.categories)
        if (!s.categories.some((x) => x.id === c.id)) {
          const same = s.categories.find((x) => x.name === c.name)
          if (same)
            seed.entries.filter((r) => r.categoryId === c.id).forEach((r) => (r.categoryId = same.id))
          else s.categories.push(c)
        }
      s.entries.push(...seed.entries)
      s.tags = [...new Set([...s.tags, ...seed.tags])]
      s.chats.push(...seed.chats)
    }
  }, true)
}
</script>
<template>
  <div class="sg-head"><h1>个人空间设置</h1></div>
  <div class="sg-section settings-nav">
    <div class="sg-tabs">
      <button
        class="sg-tab"
        v-for="(title, key) in tabs"
        :key="key"
        :aria-pressed="tab === key"
        @click="router.push('/settings/' + key)"
      >
        {{ title }}
      </button>
    </div>
  </div>
  <div class="settings-area">
    <template v-if="tab === 'profile'">
      <form @submit.prevent="prefs({ name: name.trim() || '拾光用户' })">
        <label class="sg-label"
          >显示名称<input class="sg-field" v-model="name" maxlength="16" required
        /></label>
        <div class="sg-foot"><button class="sg-primary">保存设置</button></div>
        <div class="sg-box">
          个人空间 · {{ hub.data.counts.total }} 条记录，其中 {{ samples }} 条是示例。
          <p class="sg-note">
            本机版仅在这台电脑上提供服务。可在数据管理中查看存储位置、恢复误删记录和手动备份。
          </p>
        </div>
      </form>
      <AccountSecurity />
    </template>
    <template v-else-if="tab === 'appearance'">
      <label class="sg-label"
        >主题<select
          class="sg-field"
          :value="hub.data.prefs.theme"
          @change="prefs({ theme: ($event.target as HTMLSelectElement).value as Preferences['theme'] })"
        >
          <option value="system">跟随系统</option>
          <option value="light">浅色</option>
          <option value="dark">深色</option>
        </select></label
      >
      <label class="setting-row"
        >首页山景插画<input
          type="checkbox"
          :checked="hub.data.prefs.art"
          @change="prefs({ art: !hub.data.prefs.art })"
      /></label>
      <label class="setting-row"
        >推荐问题和记录示例<input
          type="checkbox"
          :checked="hub.data.prefs.suggestions"
          @change="prefs({ suggestions: !hub.data.prefs.suggestions })"
      /></label>
    </template>
    <template v-else-if="tab === 'ai'">
      <VisionSettings />
      <label class="setting-row"
        >快速记录时推荐分类<input
          type="checkbox"
          :checked="hub.data.prefs.confirmClassification"
          @change="prefs({ confirmClassification: !hub.data.prefs.confirmClassification })"
      /></label>
    </template>
    <template v-else-if="tab === 'categories'">
      <div class="sg-flex">
        <strong class="sg-grow">分类</strong
        ><button class="sg-secondary" @click="begin()"><Plus />新建分类</button>
      </div>
      <form v-if="editing" class="sg-box" @submit.prevent="saveCat">
        <div class="sg-flex">
          <input
            required
            class="sg-field"
            v-model="editing.name"
            maxlength="16"
            placeholder="分类名称"
            aria-label="分类名称"
          /><input
            type="color"
            v-model="editing.color"
            aria-label="分类颜色"
            @change="editing.dark = editing.color"
          />
        </div>
        <label class="sg-label"
          >默认扩展字段<input
            v-model="fields"
            class="sg-field"
            maxlength="150"
            placeholder="例如 品牌、型号、保修日期"
        /></label>
        <div class="sg-foot">
          <button class="sg-primary"><Check />保存分类</button
          ><button class="sg-secondary" type="button" @click="editing = null">取消</button>
        </div>
      </form>
      <div class="setting-row" v-for="c in hub.data.categories" :key="c.id" :style="themeColor(c)">
        <i class="sg-dot" /><span class="sg-grow"
          >{{ c.name }} <small>{{ hub.data.counts.categories[c.id] ?? 0 }} 条</small></span
        >
        <button class="sg-ico" :aria-label="'编辑' + c.name" @click="begin(c)"><PenLine /></button>
        <button class="sg-ico" :aria-label="'删除' + c.name" @click="deleteCat(c)"><Trash2 /></button>
      </div>
      <div class="mt-8 mb-4"><strong>标签</strong> <small>选中已有标签可以改名或移除</small></div>
      <form class="sg-flex" @submit.prevent="saveTag()">
        <input
          required
          maxlength="32"
          v-model="tag"
          class="sg-field"
          aria-label="标签名称"
          placeholder="标签名称"
        />
        <button class="sg-secondary">{{ oldTag ? '重命名' : '添加' }}</button>
        <button
          type="button"
          v-if="oldTag"
          class="sg-ico sg-danger"
          aria-label="移除标签"
          @click="saveTag(true)"
        >
          <Trash2 />
        </button>
        <button
          type="button"
          v-if="oldTag"
          class="sg-ico"
          aria-label="取消选择"
          @click="tag = oldTag = ''"
        >
          <X />
        </button>
      </form>
      <div class="tags-block">
        <button
          v-for="t in hub.data.tags"
          class="pill"
          :key="t"
          :aria-pressed="oldTag === t"
          @click="tag = oldTag = t"
        >
          {{ t }}
        </button>
      </div>
    </template>
    <template v-else>
      <StoragePanel />
      <div class="setting-row">
        <span class="sg-grow">示例记录 · {{ samples }} 条</span
        ><button class="sg-secondary" :disabled="hub.busy" @click="toggleExamples">
          {{ samples ? '移除示例' : '载入示例' }}
        </button>
      </div>
    </template>
  </div>
</template>
<style scoped>
.settings-area {
  max-width: 640px;
  padding: 22px 0;
}
.settings-nav .sg-tabs {
  flex-wrap: wrap;
  gap: 0 20px;
}
.setting-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 54px;
  justify-content: space-between;
  border-bottom: 1px solid var(--sg-line);
  padding: 9px 0;
}
input[type='checkbox'] {
  width: 18px;
  height: 18px;
}
input[type='color'] {
  flex: none;
  border: none;
  width: 42px;
  height: 39px;
}
@media (max-width: 600px) {
  .settings-nav .sg-tabs {
    gap: 0 14px;
  }
  .settings-nav .sg-tab {
    font-size: 13px;
  }
}
</style>
