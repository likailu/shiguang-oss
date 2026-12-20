<script setup lang="ts">
import { repository } from '../data/repository'
import { scanNames, type FilePage } from '../data/types'
import { computed, watch, ref } from 'vue'
import { Search, Upload, Paperclip, Image, FileText, ArrowUpRight } from 'lucide-vue-next'
import { useHub } from '../store'
import { fileType, byteSize, themeColor } from '../data/utils'
import { uploads } from '../data/files'
const hub = useHub(),
  search = ref(''),
  filter = ref(''),
  picker = ref<HTMLInputElement>(),
  dragging = ref(false)
const tick = ref(0)
const response = ref<FilePage>(),
  page = ref(1)
const files = computed(() => response.value?.items ?? [])
watch([search, filter], () => (page.value = 1))
watch(
  [search, filter, page, () => hub.data?.revision, tick, () => hub.preview?.id],
  async ([q, kind, n, rev], _, cleanup) => {
    if (!rev) return
    const ctrl = new AbortController()
    let timer = 0
    cleanup(() => {
      ctrl.abort()
      clearTimeout(timer)
    })
    try {
      const res = await repository.files(new URLSearchParams({ q, kind, page: String(n) }), ctrl.signal)
      if (ctrl.signal.aborted) return
      if (res.revision > rev) {
        await hub.refresh()
        return
      }
      response.value = res
      if (res.items.some((f) => f.status === 'queued' || f.status === 'running'))
        timer = window.setTimeout(() => tick.value++, 1600)
      if (page.value > 1 && !res.items.length) page.value--
    } catch {
      if (!ctrl.signal.aborted) hub.toast('无法读取文件列表')
    }
  },
  { immediate: true }
)
function add(list?: FileList | null) {
  dragging.value = false
  if (!list?.length) return
  try {
    const items = uploads(list)
    if (items.length > 1) hub.batch = items
    else hub.create('', 'folder', items)
  } catch (e) {
    hub.toast((e as Error).message)
  }
  if (picker.value) picker.value.value = ''
}
</script>
<template>
  <div class="sg-head">
    <h1 class="sg-grow">文件管理</h1>
    <button class="sg-primary" @click="picker?.click()"><Upload />导入文件</button>
    <input hidden multiple type="file" ref="picker" @change="add(picker?.files)" />
  </div>
  <div class="sg-filter">
    <div class="sg-field">
      <Search /><input
        v-model="search"
        type="search"
        aria-label="搜索文件"
        placeholder="搜索文件名、识别文字或关联记录"
      />
    </div>
    <select v-model="filter" aria-label="文件类型">
      <option value="">全部类型</option>
      <option v-for="v in ['图片', 'PDF', '文本', '其他']" :key="v">{{ v }}</option>
    </select>
  </div>
  <button
    class="dropzone"
    :class="{ dragging }"
    @click="picker?.click()"
    @dragover.prevent="dragging = true"
    @dragleave="dragging = false"
    @drop.prevent="add($event.dataTransfer?.files)"
  >
    <Paperclip /><span>拖入文件、粘贴截图或点击选择</span
    ><small>保存到个人空间，每个文件不超过 25 MB</small>
  </button>
  <div class="sg-index">共 {{ response?.total ?? 0 }} 个文件 · {{ byteSize(response?.bytes ?? 0) }}</div>
  <div class="sg-row" v-for="f in files" :key="f.id">
    <button class="sg-record" @click="hub.preview = f">
      <span class="sg-tile" :style="themeColor(hub.category(f.category_id))"
        ><Image v-if="fileType(f.type) === '图片'" /><FileText v-else
      /></span>
      <span class="sg-grow"
        ><span class="sg-title sg-clip">{{ f.name }}</span
        ><span class="sg-preview sg-clip"
          >{{
            f.status
              ? scanNames[f.status] +
                (f.total && f.status === 'running' ? ' ' + f.done + '/' + f.total : '') +
                ' · '
              : ''
          }}{{ byteSize(f.size) }} · {{ f.title }}</span
        ></span
      >
    </button>
    <button class="sg-link" @click="hub.inspect = f.record_id">关联记录<ArrowUpRight /></button>
  </div>
  <div v-if="!files.length" class="sg-empty">
    {{ search || filter ? '没有匹配的文件' : '记录中添加的附件会显示在这里' }}
  </div>
  <div class="sg-foot" v-if="response && response.total > 30">
    <button class="sg-secondary" :disabled="page === 1" @click="page--">上一页</button
    ><span class="sg-grow" /><small>{{ page }} / {{ Math.ceil(response.total / 30) }}</small
    ><button class="sg-secondary" :disabled="page * 30 >= response.total" @click="page++">下一页</button>
  </div>
</template>
