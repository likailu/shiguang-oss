<script setup lang="ts">
import { ref } from 'vue'
import { repository } from '../data/repository'
import { useHub } from '../store'
const hub = useHub()
const editing = ref(false),
  busy = ref(false),
  current = ref(''),
  password = ref(''),
  repeat = ref('')
function close() {
  current.value = password.value = repeat.value = ''
  editing.value = false
}
async function save() {
  if (busy.value) return
  if (password.value !== repeat.value) return hub.toast('两次输入的密码不一致')
  busy.value = true
  try {
    await repository.password(current.value, password.value)
    close()
    hub.toast('密码已更新，其他设备需要重新登录')
  } catch (err) {
    if (err instanceof Error) hub.toast(err.message)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <form v-if="editing" @submit.prevent="save">
    <label class="sg-label"
      >原密码<input
        v-model="current"
        class="sg-field"
        type="password"
        autocomplete="current-password"
        required
    /></label>
    <label class="sg-label"
      >新密码<input
        v-model="password"
        class="sg-field"
        type="password"
        placeholder="至少 10 位"
        autocomplete="new-password"
        required
        minlength="10"
        maxlength="256"
    /></label>
    <label class="sg-label"
      >确认新密码<input
        v-model="repeat"
        class="sg-field"
        type="password"
        autocomplete="new-password"
        required
        minlength="10"
        maxlength="256"
    /></label>
    <div class="sg-foot">
      <button class="sg-primary" :disabled="busy">保存新密码</button>
      <button class="sg-secondary" type="button" @click="close">取消</button>
    </div>
  </form>
  <div v-else class="sg-flex">
    <button class="sg-secondary" @click="editing = true">修改密码</button>
    <button class="sg-secondary" :disabled="hub.busy" @click="hub.logout">退出登录</button>
  </div>
</template>
