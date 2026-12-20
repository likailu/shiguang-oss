<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { Download, X, FileText } from 'lucide-vue-next'
import { useHub } from '../store'
import { repository } from '../data/repository'
import { fileType, byteSize } from '../data/utils'
import QuickCopy from './QuickCopy.vue'
import Highlight from './Highlight.vue'
import ScanPanel from './ScanPanel.vue'
import { download } from '../data/files'
const hub = useHub(),
  modal = ref<HTMLDialogElement>()
const info = hub.preview
const type = info && fileType(info.type)
const scan = ref<InstanceType<typeof ScanPanel>>(),
  page = ref(info?.page || 1)
function close() {
  if (scan.value?.canClose() ?? true) hub.preview = undefined
}
const body = ref(''),
  start = ref(0),
  chunkSize = 60000
function showBlock(from: number) {
  start.value = Math.max(0, Math.min(from, body.value.length))
  text.value = body.value.slice(start.value, start.value + chunkSize)
}
const url = ref(''),
  text = ref(''),
  error = ref('')
let blob: Blob | undefined,
  closed = false
onMounted(async () => {
  modal.value?.showModal()
  if (!info) return
  try {
    blob = await repository.file(info.id, info.type)
    if (closed) return
    url.value = URL.createObjectURL(blob)
    if (type === '文本') {
      const bytes = await blob.arrayBuffer(),
        mark = new Uint8Array(bytes, 0, Math.min(bytes.byteLength, 2))
      const encoding =
        mark[0] === 255 && mark[1] === 254
          ? 'utf-16le'
          : mark[0] === 254 && mark[1] === 255
            ? 'utf-16be'
            : 'utf-8'
      body.value = new TextDecoder(encoding).decode(bytes)
      const lower = body.value.toLowerCase()
      const term = info.terms?.find((t) => lower.includes(t))
      showBlock(term && body.value.length > chunkSize ? lower.indexOf(term) - 160 : 0)
    }
  } catch {
    error.value = '读取失败，请检查网络和服务器上的原始文件。'
  }
})
function save() {
  if (info && blob) download(blob, info.name)
}
onBeforeUnmount(() => {
  closed = true
  modal.value?.close()
  if (url.value) URL.revokeObjectURL(url.value)
})
</script>
<template>
  <dialog ref="modal" class="preview" aria-label="附件预览" @cancel.prevent="close">
    <div class="sg-flex">
      <strong class="sg-grow sg-clip">{{ info?.name }}</strong>
      <small v-if="info">{{ byteSize(info.size) }}</small>
      <button class="sg-ico" aria-label="下载附件" :disabled="!url" @click="save"><Download /></button>
      <button class="sg-ico" aria-label="关闭预览" @click="close"><X /></button>
    </div>
    <ScanPanel
      v-if="info && (type === 'PDF' || type === '图片')"
      :file="info"
      ref="scan"
      @page="page = $event"
    />
    <div v-if="error || !info" class="sg-empty">{{ error || '附件已移除' }}</div>
    <div v-else-if="!url" class="sg-empty">正在读取…</div>
    <img
      v-else-if="type === '图片'"
      :src="url"
      :alt="info.name"
      @error="error = '无法显示此图片，请下载原件查看。'"
    />
    <iframe v-else-if="type === 'PDF'" title="PDF 文档" :key="page" :src="url + '#page=' + page" />
    <div v-else-if="type === '文本'">
      <QuickCopy :text="body" label="全文" />
      <div v-if="body.length > chunkSize" class="sg-flex">
        <button class="sg-link" :disabled="!start" @click="showBlock(start - chunkSize)">上一段</button
        ><small class="sg-grow"
          >第 {{ start + 1 }}～{{ start + text.length }} 字 · 共 {{ body.length }} 字</small
        ><button
          class="sg-link"
          :disabled="start + chunkSize >= body.length"
          @click="showBlock(start + chunkSize)"
        >
          下一段
        </button>
      </div>
      <pre><Highlight :text="text" :terms="info.terms"/></pre>
    </div>
    <div v-else class="sg-empty">
      <FileText />此格式暂不支持在线预览<br /><button class="sg-link" @click="save">下载原件</button>
    </div>
  </dialog>
</template>
