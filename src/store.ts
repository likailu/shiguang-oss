import { computed, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { setPrivate, Conflict, repository, Unauthorized, type Status } from './data/repository'
import type { Entry, Snapshot, Upload, Attachment, Brief } from './data/types'
import { sortEntries, uid } from './data/utils'
import { drafts, type Draft } from './data/drafts'
import { draft } from './data/assistant'
export const useHub = defineStore('hub', () => {
  const data = shallowRef<Brief>(null!)
  const failed = ref(false),
    busy = ref(false),
    message = ref('')
  let timer: number
  const entries = computed(() => data.value.entries.slice().sort(sortEntries))
  const channel =
    typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('shiguang-updates')
  const detail = shallowRef<Entry>(),
    related = shallowRef<Entry[]>([]),
    looking = ref(false)
  const entry = (id: string) =>
    detail.value?.id === id ? detail.value : data.value?.entries.find((e) => e.id === id)
  const previewOnly = computed(
    () =>
      !!data.value &&
      data.value.counts.samples > 0 &&
      data.value.counts.total === data.value.counts.samples
  )
  const drafted = ref(0),
    showDrafts = ref(false),
    showSearch = ref(false),
    batch = shallowRef<Upload[]>([])
  const dirty = ref(false)
  async function countDrafts() {
    drafted.value = await drafts.count().catch(() => 0)
  }
  async function resume(d: Draft) {
    if (d.entry.createdAt) {
      try {
        const existing = await repository.detail(d.entry.id)
        if (existing.entry.updatedAt !== d.entry.updatedAt) throw Error()
        detail.value = existing.entry
        inspect.value = d.entry.id
      } catch {
        if (!window.confirm('原记录已变更或暂时无法读取。将此草稿另存为新记录？仅携带本次新增的附件。'))
          return
        d.entry = {
          ...d.entry,
          id: uid(),
          createdAt: '',
          updatedAt: '',
          files: d.entry.files.filter((f) => d.files.some((u) => u.id === f.id)),
        }
      }
    }
    pending.value = d.files
    editor.value = structuredClone(d.entry)
    showDrafts.value = false
    dirty.value = true
  }
  const category = (id: string) =>
    data.value.categories.find((c) => c.id === id) ?? data.value.categories[0]
  const inspect = ref(''),
    editor = ref<Entry | null>(null),
    preview = shallowRef<Attachment>(),
    pending = shallowRef<Upload[]>([])
  watch([inspect, () => data.value?.revision], async ([id, rev], _, cleanup) => {
    if (!id || !rev) {
      detail.value = undefined
      related.value = []
      looking.value = false
      return
    }
    if (detail.value?.id !== id) {
      detail.value = undefined
      related.value = []
    }
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    looking.value = true
    try {
      const result = await repository.detail(id, ctrl.signal)
      if (ctrl.signal.aborted) return
      if (result.revision > rev && !editor.value) {
        await refresh()
        return
      }
      detail.value = result.entry
      related.value = result.related
    } catch {
      if (!ctrl.signal.aborted) {
        detail.value = undefined
        related.value = []
      }
    } finally {
      if (!ctrl.signal.aborted) looking.value = false
    }
  })
  const composerText = ref(''),
    recordMode = ref(false)
  const dark = ref(false)
  function toast(text: string) {
    message.value = text
    clearTimeout(timer)
    timer = window.setTimeout(() => (message.value = ''), 2800)
  }
  const auth = shallowRef<Status>()
  const error = ref('')
  let generation = 0
  function lock() {
    setPrivate('')
    generation++
    data.value = null!
    auth.value = { initialized: true, authenticated: false, tokenRequired: false }
    inspect.value = composerText.value = message.value = ''
    preview.value = undefined
    batch.value = []
    showSearch.value = showDrafts.value = dirty.value = false
    try {
      sessionStorage.removeItem('sg-search')
    } catch {}
    editor.value = null
    pending.value = []
    recordMode.value = false
    failed.value = false
  }
  async function logout() {
    try {
      await repository.logout()
      lock()
      channel?.postMessage('logout')
    } catch {
      toast('退出失败，请检查网络后重试')
    }
  }
  async function init() {
    const id = ++generation
    failed.value = false
    try {
      const status = await repository.status()
      if (id !== generation) return
      if (!status.authenticated) lock()
      auth.value = status
      if (!status.authenticated) return
      const space = await repository.brief()
      void countDrafts()
      if (id === generation) data.value = space
    } catch (err) {
      if (id !== generation || err instanceof Unauthorized) return
      error.value = err instanceof Error ? err.message : '无法打开个人空间'
      failed.value = true
      if (data.value) toast(error.value)
    }
  }
  async function refresh() {
    if (!data.value || busy.value) return
    try {
      const { revision } = await repository.revision()
      if (data.value && revision > data.value.revision && !busy.value && !editor.value) await init()
    } catch (err) {
      if (!(err instanceof Unauthorized)) toast('暂时无法连接拾光服务')
    }
  }
  window.addEventListener('sg-expired', lock)
  window.addEventListener('focus', refresh)
  if (channel)
    channel.onmessage = ({ data: event }) => {
      if (event === 'logout') lock()
      else if (!editor.value && !busy.value) init()
    }
  async function write(action: (revision: number) => Promise<unknown>) {
    if (busy.value || !data.value) {
      toast('正在保存，请稍后再试')
      return false
    }
    busy.value = true
    try {
      await action(data.value.revision)
      if (!data.value) return false
      generation++
      channel?.postMessage('refresh')
      try {
        const latest = await repository.brief()
        if (data.value) data.value = latest
      } catch {
        toast('保存成功，但刷新失败，请重新打开页面')
      }
      return true
    } catch (error) {
      if (error instanceof Conflict) {
        await init()
        toast(error.message || '其他页面已更新记录，请重新核对后再保存')
      } else if (!(error instanceof Unauthorized))
        toast(error instanceof Error ? error.message : '保存失败，请重试')
      return false
    } finally {
      busy.value = false
    }
  }
  function commit(values: object, files: Upload[] = []) {
    return write((revision) => repository.patch(revision, values, files))
  }
  // List-wide edits (rename tag, move a category) explicitly request all affected records.
  function update(mutator: (s: Snapshot) => void, whole = false) {
    return write(async (revision) => {
      const before = whole ? await repository.full(true) : data.value
      if (before.revision !== revision) throw new Conflict()
      const next = structuredClone(before)
      mutator(next)
      await repository.save(next, [], before)
    })
  }
  async function favorite(row: Entry) {
    if (await commit({ favorite: row.id })) toast(row.favorite ? '已取消收藏' : '已加入我的收藏')
  }
  function create(text = '', categoryId = '', uploads: Upload[] = []) {
    const e = draft(text, data.value.categories)
    e.area = data.value.access.area === 'work' ? 'work' : 'life'
    if (categoryId) e.categoryId = category(categoryId).id
    if (!data.value.prefs.confirmClassification && !categoryId)
      e.categoryId = data.value.categories[0].id
    if (!text && uploads.length) {
      e.title = uploads[0].name
      e.source = '文件导入'
    }
    pending.value = uploads
    e.files = uploads.map(({ blob, ...info }) => info)
    editor.value = e
  }
  async function ask(text: string, thread?: string) {
    const id = thread || uid()
    const done = await commit({ ask: { id, text, at: new Date().toISOString() } })
    return done ? id : ''
  }
  return {
    data,
    entries,
    failed,
    auth,
    error,
    logout,
    refresh,
    busy,
    message,
    init,
    update,
    commit,
    write,
    previewOnly,
    detail,
    looking,
    related,
    drafted,
    countDrafts,
    showDrafts,
    showSearch,
    resume,
    batch,
    dirty,
    entry,
    category,
    toast,
    favorite,
    inspect,
    editor,
    create,
    preview,
    pending,
    ask,
    composerText,
    recordMode,
    dark,
  }
})
