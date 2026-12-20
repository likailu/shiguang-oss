<script setup lang="ts">
import Activity from './Activity.vue'
import Duplicates from './Duplicates.vue'
import HealthCheck from './HealthCheck.vue'
import { ref, watch } from 'vue'
import { Download, Upload, Trash2, RotateCcw, HardDrive } from 'lucide-vue-next'
import { useHub } from '../store'
import { repository, type Page } from '../data/repository'
import { bytes, day } from '../data/utils'
import { download } from '../data/files'
import { backup } from '../data/backup'
import { readLegacy, legacyFile } from '../data/legacy'
import type { Entry, StorageInfo } from '../data/types'
const hub = useHub(),
  info = ref<StorageInfo>(),
  trash = ref<Page>(),
  page = ref(1),
  open = ref(false)
const old = ref(false),
  file = ref<HTMLInputElement>(),
  loading = ref(''),
  notice = ref(''),
  issue = ref('')
readLegacy()
  .then((d) => (old.value = !!d))
  .catch(() => {})
watch(
  [() => hub.data?.revision, page, open],
  async ([rev, n, show], _, cleanup) => {
    if (!rev) return
    const ctrl = new AbortController()
    cleanup(() => ctrl.abort())
    try {
      const value = await repository.storage()
      if (ctrl.signal.aborted) return
      info.value = value
      if (show) {
        const result = await repository.search(
          new URLSearchParams({ trash: 'true', page: String(n), size: '8' }),
          ctrl.signal
        )
        if (ctrl.signal.aborted) return
        trash.value = result
        if (n > 1 && !result.entries.length) page.value--
      }
    } catch {
      if (!ctrl.signal.aborted) issue.value = '无法读取存储信息'
    }
  },
  { immediate: true }
)
async function exportData(legacy = false) {
  if (hub.data.access.limited) return hub.toast('完整备份请切换到全部分区并解锁')
  if (hub.data.access.protected && !confirm('导出包含敏感记录和原件的未加密文件？请确认存放位置安全。'))
    return
  loading.value = '正在打包并校验附件…'
  issue.value = notice.value = ''
  try {
    if (legacy) {
      const prior = await readLegacy()
      if (prior) await backup(prior, legacyFile)
    } else {
      const blob = await repository.exportZip()
      download(blob, '拾光备份-' + day() + '.zip')
    }
    notice.value = '备份已生成，请妥善保管下载的文件。'
  } catch (e) {
    issue.value = (e as Error).message
  } finally {
    loading.value = ''
  }
}
async function restore() {
  if (hub.data.access.limited) return hub.toast('整库恢复请切换到全部分区并解锁')
  const archive = file.value?.files?.[0]
  if (!archive) return
  const revision = hub.data.revision
  loading.value = '正在检查清单和全部附件…'
  issue.value = notice.value = ''
  try {
    const preview = await repository.archive(archive, revision)
    const status = preview.verified ? '清单和附件校验通过' : '旧版 JSON 仅能检查格式和文件大小'
    const message = [
      status,
      preview.records + ' 条记录 · 回收站 ' + preview.trash + ' 条 · ' + preview.chats + ' 段对话',
      preview.files + ' 个附件 · ' + bytes(preview.bytes),
      '恢复将替换当前空间的全部记录、回收站、附件、对话及设置。登录密码不变。确定继续吗？',
    ].join('\n')
    if (!confirm(message)) return
    loading.value = '正在恢复，请保持页面打开…'
    const ok = await hub.write(async (rev) => {
      if (rev !== revision) throw new Error('数据已更新，请重新选择备份')
      await repository.archive(archive, revision, true)
    })
    if (ok) {
      open.value = false
      notice.value = '已恢复备份，' + status
      hub.toast('已恢复备份')
    } else issue.value = hub.message
  } catch (err) {
    issue.value = (err as Error).message
  } finally {
    loading.value = ''
    if (file.value) file.value.value = ''
  }
}
async function rebuild() {
  loading.value = '正在从已有记录和识别文字重建索引…'
  issue.value = notice.value = ''
  try {
    if (await hub.write(() => repository.rebuild())) notice.value = '搜索索引已重建'
    else issue.value = hub.message
  } finally {
    loading.value = ''
  }
}
async function change(row: Entry, permanent = false) {
  if (permanent && !confirm('彻底删除「' + row.title + '」和全部关联附件？此操作无法撤销。')) return
  if (await hub.commit({ [permanent ? 'purge' : 'restore']: [row.id] }))
    hub.toast(permanent ? '已彻底删除' : '记录和附件已恢复')
}
const comparing = ref(false)
</script>
<template>
  <div class="sg-flex">
    <HardDrive /><strong class="sg-grow">本机存储</strong
    ><button class="sg-link" :disabled="hub.busy || !!loading" @click="rebuild">重建搜索索引</button>
  </div>
  <template v-if="info">
    <p class="sg-note">
      {{ info.total }} 条记录（含 {{ info.samples }} 条示例） · {{ info.chats }} 段对话 ·
      {{ info.attachments }} 个附件
    </p>
    <div class="sg-box disk">
      <div class="sg-flex">
        <span class="sg-grow">数据库 {{ bytes(info.dbBytes) }}　附件 {{ bytes(info.bytes) }}</span
        ><small>可用 {{ bytes(info.diskFree) }}</small>
      </div>
      <meter :max="info.diskTotal" :value="info.diskTotal - info.diskFree" aria-label="磁盘已用空间" />
      <small
        >磁盘已用 {{ bytes(info.diskTotal - info.diskFree) }} / {{ bytes(info.diskTotal) }} ·
        附件含回收站 {{ bytes(info.trashBytes) }}</small
      >
      <details>
        <summary>查看存储位置</summary>
        <div>数据库</div>
        <code>{{ info.database }}</code>
        <div>附件目录</div>
        <code>{{ info.folder }}</code>
      </details>
    </div>
  </template>
  <button class="sg-link" @click="open = !open" :aria-expanded="open">
    <Trash2 />回收站 · {{ hub.data.counts.trash }} 条　{{ open ? '收起' : '查看' }}
  </button>
  <section v-if="open">
    <p class="sg-muted my-3">回收站中的记录不参与检索和统计。附件会保留到你彻底删除记录为止。</p>
    <div class="sg-flex trash-line" v-for="row in trash?.entries" :key="row.id">
      <div class="sg-grow sg-clip">
        <strong>{{ row.title }}</strong><br /><small
          >{{ new Date(row.deletedAt!).toLocaleDateString('zh-CN') }} 移除 ·
          {{ row.files.length }} 个附件</small
        >
      </div>
      <button class="sg-link" :disabled="hub.busy" @click="change(row)"><RotateCcw />恢复</button>
      <button class="sg-link sg-danger" :disabled="hub.busy" @click="change(row, true)">彻底删除</button>
    </div>
    <p v-if="trash && !trash.total" class="sg-muted">回收站为空</p>
    <div class="sg-foot" v-if="trash && trash.total > 8">
      <button class="sg-secondary" :disabled="page === 1" @click="page--">上一页</button
      ><span class="sg-grow" /><small>{{ page }} / {{ Math.ceil(trash.total / 8) }}</small
      ><button class="sg-secondary" :disabled="page * 8 >= trash.total" @click="page++">下一页</button>
    </div>
  </section>
  <HealthCheck />
  <details class="mt-4 text-sm" @toggle="comparing = ($event.target as HTMLDetailsElement).open">
    <summary class="cursor-pointer">检查重复记录</summary>
    <Duplicates v-if="comparing" />
  </details>
  <Activity />
  <h3 class="mt-6 font-semibold">手动备份</h3>
  <p class="sg-note">
    ZIP
    包含记录、对话、设置、回收站和附件原件，恢复前会校验文件。备份未加密，不含密码和浏览器草稿。兼容旧版
    JSON。
  </p>
  <div class="sg-flex actions">
    <button class="sg-primary" :disabled="!!loading || hub.busy" @click="exportData()">
      <Download />导出备份
    </button>
    <button class="sg-secondary" :disabled="!!loading || hub.busy" @click="file?.click()">
      <Upload />恢复备份
    </button>
    <button v-if="old" class="sg-secondary" :disabled="!!loading" @click="exportData(true)">
      导出旧版浏览器数据
    </button>
    <input type="file" accept=".zip,.json" ref="file" hidden @change="restore" />
  </div>
  <div v-if="loading || issue || notice" role="status" class="sg-note" :class="{ 'sg-danger': issue }">
    {{ loading || issue || notice }}
  </div>
</template>
<style scoped>
.disk {
  display: grid;
  gap: 8px;
  overflow-wrap: anywhere;
}
meter {
  width: 100%;
  height: 11px;
  accent-color: var(--sg-accent);
}
summary {
  cursor: pointer;
  color: var(--sg-accent);
  font-size: 13px;
}
details div {
  margin-top: 8px;
}
code {
  font: 12px/1.7 monospace;
  color: var(--sg-2);
  user-select: all;
}
.actions {
  flex-wrap: wrap;
}
.trash-line {
  padding: 12px 0;
  border-bottom: 1px solid var(--sg-line);
}
</style>
