<script setup lang="ts">
import { ref, watch, onBeforeUnmount, onMounted } from 'vue'
import { useHub } from '../store'
import { repository, Conflict } from '../data/repository'
import { paint } from '../landscape'

const props = defineProps<{ setup: boolean; tokenRequired: boolean }>()
const hub = useHub()
const password = ref(''),
  repeat = ref(''),
  token = ref(''),
  busy = ref(false),
  error = ref('')
const art = ref<HTMLCanvasElement>()
function draw() {
  if (art.value) paint(art.value, hub.dark)
}
const observer = new ResizeObserver(draw)
onMounted(() => observer.observe(art.value!))
onBeforeUnmount(() => observer.disconnect())
watch(() => hub.dark, draw)

async function enter() {
  if (busy.value) return
  if (props.setup && repeat.value !== password.value) {
    error.value = '两次输入的密码不一致'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await repository.login(props.setup, password.value, token.value)
    password.value = repeat.value = token.value = ''
    await hub.init()
  } catch (err) {
    if (err instanceof Conflict) await hub.init()
    error.value = err instanceof Error ? err.message : '无法登录，请重试'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="signin">
    <canvas ref="art" aria-hidden="true" />
    <form @submit.prevent="enter">
      <input type="hidden" autocomplete="username" value="拾光" />
      <div class="sg-brand"><img src="/shiguang.svg" class="sg-mark" alt="" />拾光</div>
      <h1>{{ setup ? '设置个人空间密码' : '欢迎回来' }}</h1>
      <p v-if="setup" class="sg-note">
        首次进入请设置至少 10
        位密码。若当前浏览器存有旧版数据，将在首次打开空白空间时复制到服务器，原数据保留。
      </p>
      <label class="sg-label" v-if="setup && tokenRequired"
        >初始化口令
        <input
          class="sg-field"
          type="password"
          placeholder="部署时生成的 SG_SETUP_TOKEN"
          autocomplete="off"
          required
          v-model="token"
        />
      </label>
      <label class="sg-label"
        >{{ setup ? '新密码' : '个人空间密码' }}
        <input
          class="sg-field"
          type="password"
          required
          :minlength="setup ? 10 : 1"
          maxlength="256"
          :autocomplete="setup ? 'new-password' : 'current-password'"
          v-model="password"
        />
      </label>
      <label class="sg-label" v-if="setup"
        >确认密码
        <input
          class="sg-field"
          type="password"
          required
          minlength="10"
          maxlength="256"
          autocomplete="new-password"
          v-model="repeat"
        />
      </label>
      <div v-if="error" role="alert" class="sg-danger">{{ error }}</div>
      <button class="sg-primary" :disabled="busy">
        {{ busy ? '正在打开…' : setup ? '设置密码并进入' : '登录' }}
      </button>
    </form>
  </main>
</template>

<style scoped>
.signin {
  display: grid;
  justify-items: center;
  align-content: start;
  min-height: 100dvh;
  padding: clamp(140px, 21vh, 230px) 20px 48px;
}
form {
  width: min(100%, 380px);
  position: relative;
  background: var(--sg-bg);
  border: 1px solid var(--sg-line);
  border-radius: 20px;
  padding: clamp(22px, 5vw, 34px);
  box-shadow: 0 16px 60px var(--sg-shade);
}
.sg-brand {
  padding: 0;
  margin-bottom: 20px;
}
h1 {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.5px;
}
.sg-note {
  font-size: 13px;
  margin: 10px 0 18px;
}
.sg-danger {
  margin-top: 14px;
  font-size: 13px;
}
button {
  width: 100%;
  margin-top: 24px;
  font-size: 14px;
  min-height: 42px;
}
</style>
