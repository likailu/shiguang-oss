<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { X, Trash2 } from 'lucide-vue-next'
import { drafts, type Draft } from '../data/drafts'
import { draft } from '../data/assistant'
import { byteSize } from '../data/utils'
import { checkUploads } from '../data/review'
import { useHub } from '../store'
const hub = useHub(),
  modal = ref<HTMLDialogElement>(),
  items = shallowRef<Draft[]>([]),
  error = ref('')
const category = ref(hub.category('folder').id)
const checks = ref<
  Record<string, { title: string; target: string; index: number; action: 'keep' | 'link' | 'skip' }>
>({})
const checking = ref(false)
const selected = computed(() => hub.batch.filter((f) => checks.value[f.id]?.action !== 'skip'))
function close() {
  if (hub.busy) return
  hub.showDrafts = false
  hub.batch = []
}
onMounted(async () => {
  modal.value?.showModal()
  if (hub.showDrafts) items.value = await drafts.list().catch(() => [])
  else {
    const files = hub.batch
    checking.value = true
    try {
      const { matches, hashes } = await checkUploads(files)
      hashes.forEach((digest, i) => {
        const found = matches.find((m) => m.digest === digest)
        const index = hashes.indexOf(digest)
        if (found || index < i)
          checks.value[files[i].id] = {
            target: found?.id || '',
            index: found ? -1 : index,
            title: found?.title || files[index].name,
            action: 'keep',
          }
      })
    } catch {
      error.value = '重复检查失败。可返回重试，或继续保留所选文件。'
    } finally {
      checking.value = false
    }
  }
})
async function drop(id: string) {
  if (!confirm('确定丢弃此草稿和未提交的附件吗？')) return
  await drafts.remove(id)
  items.value = items.value.filter((d) => d.entry.id !== id)
  await hub.countDrafts()
  if (!items.value.length) close()
}
function merge() {
  const files = selected.value
  close()
  hub.create('', category.value, files)
}
async function separate() {
  const files = selected.value,
    now = new Date().toISOString()
  const entries = files.map(({ blob, ...info }) => ({
    ...draft('', hub.data.categories),
    categoryId: category.value,
    title: info.name,
    source: '文件导入',
    files: [info],
    createdAt: now,
    updatedAt: now,
  }))
  const links: string[][] = []
  files.forEach((f, i) => {
    const info = checks.value[f.id]
    if (info?.action === 'link') {
      const earlier = hub.batch[info.index]
      const target = info.target || entries.find((e) => e.files[0].id === earlier?.id)?.id
      if (target) links.push([entries[i].id, target])
    }
  })
  if (await hub.commit({ entries, links }, files)) {
    close()
    hub.toast('已分别保存 ' + entries.length + ' 条记录')
  } else error.value = hub.message
}
</script>
<template>
  <dialog
    class="sg-pop"
    ref="modal"
    :aria-label="hub.showDrafts ? '草稿箱' : '批量导入'"
    @cancel.prevent="close"
  >
    <div class="sg-flex">
      <h2 class="sg-grow">{{ hub.showDrafts ? '草稿箱' : '批量导入' }}</h2>
      <button class="sg-ico" aria-label="关闭" @click="close"><X /></button>
    </div>
    <template v-if="hub.showDrafts">
      <p class="sg-note">未提交的内容只保存在此浏览器，保存记录后会移出草稿箱。</p>
      <div class="sg-row" v-for="item in items" :key="item.entry.id">
        <button class="sg-record" @click="hub.resume(item)">
          <span class="sg-grow"
            ><span class="sg-title sg-clip">{{
              item.entry.title || item.entry.text || '未命名草稿'
            }}</span>
            <small
              >{{ new Date(item.at).toLocaleString('zh-CN') }} ·
              {{ item.entry.files.length }} 个附件</small
            ></span
          >
        </button>
        <button class="sg-ico" aria-label="丢弃草稿" @click="drop(item.entry.id)"><Trash2 /></button>
      </div>
    </template>
    <template v-else>
      <p class="sg-note">
        已选择 {{ hub.batch.length }} 个文件。可以分别保存为独立记录，或合并后继续编辑。
      </p>
      <p class="sg-note" v-if="checking">正在检查是否有相同原件…</p>
      <p class="sg-note" v-else-if="Object.keys(checks).length">
        发现相同原件，可单独选择跳过、关联或保留。选择关联时请分别保存。
      </p>
      <div class="file-list">
        <div class="sg-flex" v-for="f in hub.batch" :key="f.id">
          <span class="sg-grow sg-clip">{{ f.name }}</span><small>{{ byteSize(f.size) }}</small>
          <label v-if="checks[f.id]" style="max-width: 50%" class="sg-clip"
            >与 {{ checks[f.id].title }} 相同<select class="sg-field" v-model="checks[f.id].action">
              <option value="keep">分别保留</option>
              <option value="skip">跳过</option>
              <option value="link">关联记录</option>
            </select></label
          >
        </div>
      </div>
      <label class="sg-label"
        >分类<select class="sg-field" v-model="category">
          <option v-for="c in hub.data.categories" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select></label
      >
      <p v-if="error" class="sg-danger" role="alert">{{ error }}</p>
      <div class="sg-foot">
        <button
          class="sg-primary"
          :disabled="hub.busy || checking || !selected.length"
          @click="separate"
        >
          分别保存</button
        ><button
          class="sg-secondary"
          :disabled="
            hub.busy ||
            checking ||
            !selected.length ||
            Object.values(checks).some((x) => x.action === 'link')
          "
          @click="merge"
        >
          合并为一条记录
        </button>
      </div>
    </template>
  </dialog>
</template>
<style scoped>
.file-list {
  max-height: 32vh;
  overflow: auto;
}
.file-list > div {
  padding: 6px 0;
}
</style>
