<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { X, Star, PenLine, Check, Paperclip, Trash2, Tags, Plus } from 'lucide-vue-next'
import { useHub } from '../store'
import { themeColor, money, tokens, byteSize, flowNames } from '../data/utils'
import { drafts } from '../data/drafts'
import { uploads } from '../data/files'
import Glyph from './Glyph.vue'
import QuickCopy from './QuickCopy.vue'
import Templates from './Templates.vue'
import DossierEditor from './DossierEditor.vue'
import Activity from './Activity.vue'
import Ledger from './Ledger.vue'
import ReviewPanel from './ReviewPanel.vue'
import { checkUploads, type Evidence } from '../data/review'
import RecordRow from './RecordRow.vue'
const hub = useHub(),
  modal = ref<HTMLDialogElement>(),
  fileInput = ref<HTMLInputElement>()
const current = computed(() => hub.entry(hub.inspect))
const e = computed(() => hub.editor),
  r = computed(() => e.value || current.value)
const category = computed(() => hub.category(r.value?.categoryId || ''))
const fields = computed(() => [
  ...new Set([...category.value.fields, ...Object.keys(e.value?.metadata ?? {})]),
])
const extra = ref(''),
  tagText = ref(''),
  error = ref(''),
  removing = ref(false)
const related = computed(() => hub.related)
const leaving = ref(false),
  draftStatus = ref(''),
  form = ref<HTMLFormElement>()
let timer = 0
async function keep() {
  const row = e.value
  if (!row) return false
  if (row.sensitive || current.value?.sensitive) {
    draftStatus.value = '敏感内容不保留浏览器草稿'
    await drafts.remove(row.id).catch(() => {})
    await hub.countDrafts()
    return false
  }
  clearTimeout(timer)
  try {
    await drafts.put(
      { ...row, tags: [...new Set([...row.tags, ...tokens(tagText.value)])] },
      hub.pending
    )
    await hub.countDrafts()
    draftStatus.value = '草稿已保存在此浏览器'
    return true
  } catch {
    draftStatus.value = '草稿保存失败，请检查浏览器空间'
    return false
  }
}
watch(
  [e, tagText],
  ([row]) => {
    clearTimeout(timer)
    if (!row) {
      hub.dirty = false
      return
    }
    const original = current.value
    if (
      !hub.dirty &&
      ((original &&
        JSON.stringify(row) ===
          JSON.stringify({
            ...original,
            area: original.area ?? 'life',
            flow: original.flow ?? 'expense',
          })) ||
        (!original &&
          !row.title &&
          !row.text &&
          !row.files.length &&
          !row.cost &&
          !row.km &&
          !row.tags.length &&
          !Object.keys(row.metadata).length &&
          !tagText.value))
    )
      return
    hub.dirty = true
    draftStatus.value = '正在暂存草稿…'
    timer = window.setTimeout(keep, 450)
  },
  { deep: true, immediate: true }
)
function key(ev: KeyboardEvent) {
  if (!e.value || hub.busy || leaving.value || ev.isComposing) return
  if ((ev.metaKey || ev.ctrlKey) && ['Enter', 's'].includes(ev.key)) {
    ev.preventDefault()
    if (ev.key === 's') void keep()
    else form.value?.requestSubmit()
  }
}
function paste(ev: ClipboardEvent) {
  if (!e.value || !ev.clipboardData?.files.length || leaving.value) return
  ev.preventDefault()
  pick(ev.clipboardData.files)
}
onMounted(() => {
  modal.value?.showModal()
  window.addEventListener('keydown', key)
  window.addEventListener('paste', paste)
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  window.removeEventListener('keydown', key)
  window.removeEventListener('paste', paste)
  modal.value?.close()
})
watch([() => hub.inspect, () => hub.editor?.id], async () => {
  removing.value = false
  tagText.value = ''
  extra.value = ''
  error.value = ''
  await nextTick()
  modal.value?.scrollTo(0, 0)
})
async function toggleBooked() {
  const row = current.value
  if (
    !row ||
    !confirm(row.booked === false ? '重新计入这笔金额？' : '保留凭证和原始金额，从统计中排除这笔收支？')
  )
    return
  await hub.commit({
    entries: [{ ...row, booked: row.booked === false, updatedAt: new Date().toISOString() }],
  })
}
function edit() {
  if (!current.value) return
  hub.pending = []
  hub.dirty = false
  hub.editor = {
    ...structuredClone(current.value),
    area: current.value.area ?? 'life',
    flow: current.value.flow ?? 'expense',
  }
}
function finish(all = true) {
  clearTimeout(timer)
  leaving.value = false
  hub.dirty = false
  hub.editor = null
  hub.pending = []
  if (all) hub.inspect = ''
}
function close() {
  if (hub.busy) return
  if (e.value && hub.dirty) leaving.value = true
  else finish()
}
async function leave(saveDraft: boolean) {
  if (!e.value) return
  clearTimeout(timer)
  if (saveDraft) {
    if (!(await keep())) return
  } else {
    await drafts.remove(e.value.id).catch(() => {})
    await hub.countDrafts()
  }
  if (e.value.source === '快速记录') hub.composerText = ''
  finish()
  if (saveDraft) hub.toast('已存至草稿箱')
}
function cancel() {
  if (leaving.value) leaving.value = false
  else if (removing.value) removing.value = false
  else if (e.value && !hub.dirty) finish(false)
  else close()
}
function setTag(t: string) {
  if (!e.value) return
  e.value.tags = e.value.tags.includes(t) ? e.value.tags.filter((x) => x !== t) : [...e.value.tags, t]
}
function addTags() {
  if (e.value) e.value.tags = [...new Set([...e.value.tags, ...tokens(tagText.value)])]
  tagText.value = ''
}
function addField() {
  const name = extra.value.trim()
  if (!e.value || !name) return
  if (fields.value.includes(name) || name in Object.prototype) {
    error.value = '请换一个字段名称'
    return
  }
  e.value.metadata[name] = ''
  extra.value = ''
  error.value = ''
}
function pick(files: FileList | null) {
  if (!files || !e.value) return
  try {
    const list = uploads(files)
    hub.pending = [...hub.pending, ...list]
    e.value.files.push(...list.map(({ blob, ...info }) => info))
    error.value = ''
  } catch (err) {
    error.value = String((err as Error).message)
  }
  if (fileInput.value) fileInput.value.value = ''
}
const duplicates = ref<Evidence[]>([]),
  checking = ref(false)
watch(
  e,
  () => {
    duplicates.value = []
  },
  { deep: true }
)
async function save(mode: 'normal' | 'keep' | 'link' = 'normal', target?: string) {
  if (checking.value || hub.busy) return
  if (!e.value) return
  addTags()
  if (hub.busy) return
  const next = JSON.parse(JSON.stringify(e.value)) as NonNullable<typeof e.value>
  next.title =
    next.title.trim() || (next.text.trim().split('\n')[0] || next.files[0]?.name || '').slice(0, 255)
  next.text = next.text.trim()
  if (!next.title || (!next.text && !next.files.length)) {
    error.value = '请添加正文或附件。'
    return
  }
  if (!hub.data.categories.some((c) => c.id === next.categoryId)) {
    error.value = '请选择一个有效分类'
    return
  }
  const old = hub.entry(next.id)
  if (next.createdAt && old?.updatedAt !== next.updatedAt) {
    error.value = '这条记录在其他页面有变化，请关闭后重新打开。'
    return
  }
  if (old?.categoryId !== next.categoryId) delete next.icon
  if (old && old.categoryId !== next.categoryId) next.organized = true
  next.cost = typeof next.cost === 'number' ? next.cost : null
  next.km = typeof next.km === 'number' ? next.km : null
  next.metadata = Object.fromEntries(Object.entries(next.metadata).filter(([, v]) => v.trim()))
  next.updatedAt = new Date().toISOString()
  if (!next.createdAt) next.createdAt = next.updatedAt
  if (next.source === '示例') next.source = '手动录入'
  const ids = new Set(next.files.map((f) => f.id))
  const added = hub.pending.filter((f) => ids.has(f.id))
  if (
    mode === 'normal' &&
    (added.length ||
      ((!old || old.cost !== next.cost || old.metadata['订单号'] !== next.metadata['订单号']) &&
        (next.cost != null || next.metadata['订单号'] || /订单|单号/.test(next.text))))
  ) {
    checking.value = true
    const state = JSON.stringify(e.value)
    try {
      const { matches, hashes } = await checkUploads(added, next.id, next.text, next.metadata['订单号'])
      if (state !== JSON.stringify(e.value)) return
      if (new Set(hashes).size < hashes.length)
        matches.push({
          id: '',
          title: '本次选择了多个相同原件',
          date: '',
          cost: null,
          flow: 'expense',
          reason: '重复附件',
        })
      if (matches.length) {
        duplicates.value = matches
        return
      }
    } catch (err) {
      error.value = (err as Error).message
      return
    } finally {
      checking.value = false
    }
  }
  if (mode === 'link') {
    next.cost = old?.cost ?? null
    next.flow = old?.flow ?? 'expense'
  }
  const ok = await hub.commit(
    {
      entries: [next],
      links: target ? [[next.id, target]] : [],
      tags: [...new Set([...hub.data.tags, ...next.tags])],
    },
    hub.pending.filter((f) => ids.has(f.id))
  )
  if (!ok) {
    error.value = hub.message
    return
  }
  if (!old && next.source === '快速记录') {
    hub.composerText = ''
    hub.recordMode = false
  }
  clearTimeout(timer)
  await drafts.remove(next.id).catch(() => {})
  await hub.countDrafts()
  hub.detail = next
  finish(false)
  hub.inspect = next.id
  hub.toast(old ? '记录已更新' : '已保存到个人空间')
}
async function remove() {
  const id = hub.inspect
  if (await hub.commit({ delete: [id] })) {
    close()
    hub.toast('已移到回收站，可在数据管理中恢复')
  }
}
</script>
<template>
  <dialog
    class="sg-drawer"
    ref="modal"
    aria-label="记录面板"
    @cancel.prevent="cancel"
    @click.self="$event.clientX < modal!.getBoundingClientRect().left && close()"
  >
    <div class="sg-flex">
      <h2 class="sg-grow">
        {{
          removing
            ? '删除这条记录？'
            : e
              ? e.createdAt
                ? '编辑记录'
                : e.text
                  ? '确认记录'
                  : '新建记录'
              : '记录详情'
        }}
      </h2>
      <button class="sg-ico" aria-label="关闭面板" :disabled="hub.busy" @click="close"><X /></button>
    </div>
    <template v-if="leaving">
      <div class="sg-note">还有未保存的修改。要把内容和新增附件留在本浏览器的草稿箱吗？</div>
      <div class="sg-foot">
        <button v-if="!e?.sensitive" class="sg-primary" @click="leave(true)">保留草稿</button
        ><button class="sg-secondary" @click="leaving = false">继续编辑</button
        ><button class="sg-link sg-danger" @click="leave(false)">放弃修改</button>
      </div>
      <p class="sg-note">{{ draftStatus }}</p>
    </template>
    <template v-else-if="removing">
      <div class="sg-note">“{{ r?.title }}”和关联附件将移到回收站，可在数据管理中恢复。</div>
      <div class="sg-foot">
        <button class="sg-secondary sg-danger" @click="remove">移到回收站</button
        ><button class="sg-secondary" @click="cancel">取消</button>
      </div>
    </template>
    <form
      v-else-if="e"
      ref="form"
      @submit.prevent="save()"
      @dragover.prevent
      @drop.prevent="pick($event.dataTransfer?.files || null)"
    >
      <Templates :pending-tags="tagText" @applied="tagText = ''" />
      <div class="sg-flex flex-wrap mt-2">
        <select v-model="e.area" aria-label="所属分区" :disabled="hub.data.access.area !== 'all'">
          <option value="life">生活分区</option>
          <option value="work">工作分区</option>
        </select>
        <label class="text-sm" v-if="hub.data.access.unlocked"
          ><input type="checkbox" v-model="e.sensitive" /> 敏感记录</label
        >
        <small v-else>解锁后可标记敏感</small>
      </div>
      <div v-if="!e.createdAt && e.source === '快速记录'" class="sg-box">
        已按文字预填，请核对日期和金额类型。
      </div>
      <label class="sg-label"
        >标题 · 留空时取首行或文件名<input
          v-model="e.title"
          class="sg-field"
          maxlength="255"
          placeholder="给记录起个标题"
      /></label>
      <label class="sg-label"
        >内容<textarea
          class="sg-field"
          v-model="e.text"
          maxlength="50000"
          rows="4"
          placeholder="写下原始内容…"
        />
      </label>
      <div class="sg-flow-fields">
        <label class="sg-label sg-grow"
          >分类<select v-model="e.categoryId" class="sg-field">
            <option v-for="c in hub.data.categories" :value="c.id" :key="c.id">{{ c.name }}</option>
          </select></label
        >
        <label class="sg-label sg-grow"
          >发生日期<input class="sg-field" type="date" required v-model="e.date"
        /></label>
      </div>
      <div class="sg-flex">
        <label class="sg-label sg-grow"
          >金额类型<select class="sg-field" v-model="e.flow">
            <option v-for="(label, key) in flowNames" :key="key" :value="key">{{ label }}</option>
          </select></label
        >
        <label class="sg-label sg-grow"
          >金额（元）<input
            v-model.number="e.cost"
            class="sg-field"
            type="number"
            step="0.01"
            min="0"
            max="999999999"
            placeholder="选填"
        /></label>
        <label class="sg-label sg-grow"
          >跑步里程（公里）<input
            v-model.number="e.km"
            class="sg-field"
            type="number"
            step="0.01"
            min="0"
            max="999999"
            placeholder="选填"
        /></label>
      </div>
      <div class="sg-label">标签</div>
      <div class="tags-block">
        <button
          type="button"
          class="pill"
          v-for="tag in [...new Set([...hub.data.tags, ...e.tags])]"
          :key="tag"
          :aria-pressed="e.tags.includes(tag)"
          @click="setTag(tag)"
        >
          {{ tag }}
        </button>
      </div>
      <div class="sg-flex">
        <input
          class="sg-field"
          maxlength="120"
          aria-label="输入标签"
          placeholder="空格分隔多个标签"
          v-model="tagText"
          @keydown.enter.prevent="addTags"
        />
        <button type="button" aria-label="添加标签" class="sg-ico" @click="addTags"><Tags /></button>
      </div>
      <details class="extra-fields" :open="!!Object.keys(e.metadata).length">
        <summary>更多字段 · {{ fields.length }}</summary>
        <label class="sg-label"
          >发生时间<input class="sg-field" type="time" required v-model="e.time"
        /></label>
        <label v-for="field in fields" :key="field" class="sg-label"
          >{{ field
          }}<input class="sg-field" v-model="e.metadata[field]" maxlength="1000" placeholder="选填"
        /></label>
        <div class="sg-flex mt-3">
          <input
            class="sg-field"
            maxlength="20"
            placeholder="新字段名称"
            v-model="extra"
            @keydown.enter.prevent="addField"
          />
          <button type="button" class="sg-ico" aria-label="新增字段" @click="addField"><Plus /></button>
        </div>
      </details>
      <div v-for="f in e.files" :key="f.id" class="sg-flex py-2">
        <span class="sg-grow sg-clip">{{ f.name }}</span><small>{{ byteSize(f.size) }}</small
        ><button
          class="sg-ico"
          type="button"
          aria-label="移除附件"
          @click="e.files = e.files.filter((x) => x.id !== f.id)"
        >
          <X />
        </button>
      </div>
      <input type="file" ref="fileInput" hidden multiple @change="pick(fileInput?.files || null)" />
      <button class="sg-link" type="button" @click="fileInput?.click()">
        <Paperclip />添加附件 · 单个不超过 25 MB
      </button>
      <p class="sg-meta mt-2" v-if="e.cost != null && e.flow === 'pending'">
        金额待确认，不会计入收支。
      </p>
      <p class="sg-meta mt-2">{{ draftStatus || '可粘贴截图 · ⌘ / Ctrl + Enter 保存' }}</p>
      <div v-if="error" class="sg-danger mt-3" role="alert">{{ error }}</div>
      <div v-if="duplicates.length" class="sg-box mt-3" role="status">
        <strong>发现可能重复的凭证</strong>
        <p class="sg-note">不想重复导入时可跳过。关联将保留本条记录和原件，新记录不再计入金额。</p>
        <div v-for="m in duplicates" :key="m.id" class="sg-note">
          <span
            >{{ m.reason }} · {{ m.title }} {{ m.date }} {{ m.cost == null ? '' : money(m.cost) }}</span
          >
          <button type="button" v-if="m.id" class="sg-link" @click="save('link', m.id)">
            关联已有记录
          </button>
        </div>
        <div class="sg-foot">
          <button type="button" class="sg-secondary" @click="leave(true)">跳过并保留草稿</button>
          <button type="button" class="sg-primary" @click="save('keep')">分别保留</button>
        </div>
      </div>
      <div v-else class="sg-foot editor-foot">
        <button type="submit" class="sg-primary" :disabled="hub.busy || checking">
          <Check />保存记录</button
        ><button type="button" class="sg-secondary" @click="cancel">取消</button>
      </div>
    </form>
    <template v-else-if="r">
      <div class="sg-box">
        <div class="sg-flex">
          <span class="sg-tile" :style="themeColor(category)"
            ><Glyph :name="r.icon || category.icon" /></span
          >{{ category.name }}<span class="sg-grow" />
          <button
            class="sg-ico sg-fav"
            :aria-pressed="r.favorite"
            aria-label="切换收藏"
            @click="hub.favorite(r)"
          >
            <Star />
          </button>
        </div>
        <h3>{{ r.title }}</h3>
        <div class="sg-meta">
          {{ r.date }}　{{ r.time }} · {{ r.source }} · {{ r.area === 'work' ? '工作' : '生活'
          }}{{ r.sensitive ? ' · 敏感' : '' }}
        </div>
        <div v-if="r.cost != null || r.km != null" class="sg-money mt-2">
          {{ r.cost != null ? flowNames[r.flow ?? 'expense'] + ' ' + money(r.cost) : '' }}
          {{ r.km != null ? r.km + ' 公里' : '' }}
        </div>
      </div>
      <small>原始内容</small>
      <div class="sg-note">{{ r.text || '见下方附件' }}</div>
      <QuickCopy :text="r.text" label="正文" :fields="r.metadata" />
      <div class="tags-block">
        <span class="pill" v-for="tag in r.tags" :key="tag"># {{ tag }}</span>
      </div>
      <div v-for="(v, k) in r.metadata" :key="k" class="py-1">
        <small>{{ k }}　</small>{{ v }}
      </div>
      <button class="sg-source" v-for="f in r.files" :key="f.id" @click="hub.preview = f">
        <Paperclip /><span class="sg-grow sg-clip">{{ f.name }}</span
        ><small>{{ byteSize(f.size) }}</small>
      </button>
      <div v-if="r.source !== '示例'" class="sg-flex flex-wrap">
        <Ledger :row="r" :key="'ledger-' + r.id" />
        <button
          class="sg-link mt-2"
          v-if="r.organized || r.later"
          :disabled="hub.busy"
          @click="
            hub.commit({
              entries: [
                { ...r, organized: false, later: undefined, updatedAt: new Date().toISOString() },
              ],
            })
          "
        >
          重新待处理
        </button>
        <button v-if="r.cost != null" class="sg-link mt-2" :disabled="hub.busy" @click="toggleBooked">
          {{ r.booked === false ? '仅作凭证 · 恢复计入' : '仅作凭证，不计入统计' }}
        </button>
      </div>
      <DossierEditor v-if="r.source !== '示例'" :row="r" :key="'dossier-' + r.id" />
      <ReviewPanel v-if="r.source !== '示例'" :key="r.id" :row="r" />
      <Activity :record="r.id" :key="'history-' + r.id" />
      <div class="sg-foot">
        <button class="sg-primary" :disabled="hub.looking" @click="edit"><PenLine />编辑记录</button
        ><button class="sg-secondary sg-danger" @click="removing = true"><Trash2 />删除</button>
      </div>
      <div v-if="related.length" class="mt-9">
        <small>关联记录 · 同分类或标签</small
        ><RecordRow v-for="x in related" :row="x" short :key="x.id" />
      </div>
      <div v-if="hub.message" class="sg-meta mt-3">{{ hub.message }}</div>
    </template>
    <div class="sg-empty" v-else>{{ hub.looking ? '正在打开…' : '记录已移除或暂时无法打开' }}</div>
  </dialog>
</template>
