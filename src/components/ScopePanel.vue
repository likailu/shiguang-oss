<script setup lang="ts">
import { ref } from 'vue'
import { Lock, LockOpen, X } from 'lucide-vue-next'
import { send, setPrivate, setArea } from '../data/repository'
import { useHub } from '../store'
import { useRouter } from 'vue-router'
const hub = useHub(),
  router = useRouter(),
  modal = ref<HTMLDialogElement>(),
  password = ref(''),
  issue = ref(''),
  saving = ref(false)
const emit = defineEmits<{ close: [] }>()
const names = { all: '全部分区', life: '生活', work: '工作' }
async function apply(mode: 'unlock' | 'lock' | 'area', area = 'all') {
  if (saving.value || hub.busy) return
  issue.value = ''
  saving.value = true
  try {
    if (mode === 'area') setArea(area)
    else if (mode === 'unlock')
      setPrivate((await send('access/unlock', 'POST', { password: password.value })).token)
    else {
      await send('access/lock', 'POST', {})
      setPrivate('')
    }
    password.value = ''
    sessionStorage.removeItem('sg-search')
    hub.composerText = ''
    hub.showSearch = false
    hub.preview = undefined
    hub.inspect = ''
    modal.value?.close()
    emit('close')
    await router.replace('/library')
    await hub.init()
    if (mode === 'lock') location.reload()
  } catch (e) {
    issue.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
function openPanel() {
  issue.value = ''
  modal.value?.showModal()
}
</script>
<template>
  <button
    class="sg-item"
    :aria-label="'分区与隐私 · ' + names[hub.data.access.area]"
    title="分区与隐私"
    @click="openPanel"
  >
    <LockOpen v-if="hub.data.access.unlocked" /><Lock v-else /><span
      >{{ names[hub.data.access.area] }} · {{ hub.data.access.unlocked ? '已解锁' : '隐私' }}</span
    >
  </button>
  <dialog class="sg-pop" aria-label="分区与隐私" ref="modal" @close="password = ''">
    <div class="sg-flex">
      <h2 class="sg-grow">分区与隐私</h2>
      <button class="sg-ico" aria-label="关闭分区" @click="modal?.close()"><X /></button>
    </div>
    <div class="tags-block my-3">
      <button
        v-for="(name, k) in names"
        :key="k"
        class="pill"
        :aria-pressed="hub.data.access.area === k"
        @click="apply('area', k)"
      >
        {{ name }}
      </button>
    </div>
    <p class="sg-note">
      分区控制本页的检索、统计和导出范围。敏感记录默认隐藏，在本页解锁后可查看和标记，刷新页面会重新锁定。
    </p>
    <p class="sg-note">
      保护仅限应用内访问。数据库、原件和完整备份未加密。标记敏感记录时，已有个人对话也会受保护，防止提问泄露内容。
    </p>
    <form v-if="!hub.data.access.unlocked" @submit.prevent="apply('unlock')">
      <label class="sg-label"
        >验证个人空间密码<input
          class="sg-field"
          v-model="password"
          type="password"
          autocomplete="current-password"
          required
      /></label>
      <div class="sg-foot"><button class="sg-primary" :disabled="saving">解锁敏感内容</button></div>
    </form>
    <button v-else class="sg-primary" @click="apply('lock')" :disabled="saving">立即锁定</button>
    <p role="alert" v-if="issue" class="sg-note">{{ issue }}</p>
  </dialog>
</template>
