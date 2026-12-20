<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { Sparkles, PenLine, ArrowUp, ArrowRight } from 'lucide-vue-next'
import { isNote } from '../data/assistant'
import { useHub } from '../store'
const hub = useHub(),
  router = useRouter(),
  input = ref<HTMLTextAreaElement>()
const props = defineProps<{ thread?: string }>()
function switchMode(v: boolean) {
  hub.recordMode = v
  input.value?.focus()
}
async function send() {
  const text = hub.composerText.trim()
  if (!text) {
    hub.toast(hub.recordMode ? '请先写下要记录的内容' : '请输入一个问题')
    input.value?.focus()
    return
  }
  if (hub.recordMode || isNote(text)) {
    hub.create(text)
    return
  }
  const id = await hub.ask(text, props.thread)
  if (id) {
    hub.composerText = ''
    router.push('/chat/' + id)
  }
}
function enter(e: KeyboardEvent) {
  if (!e.shiftKey && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault()
    send()
  }
}
</script>
<template>
  <div class="sg-composer">
    <textarea
      ref="input"
      v-model="hub.composerText"
      aria-label="输入问题或记录"
      rows="2"
      maxlength="5000"
      :placeholder="
        hub.recordMode
          ? '写下一件事，例如“今天买咖啡花了 32 元”'
          : thread
            ? '继续追问，或开始一个新问题…'
            : '问问你的数据，或直接说“帮我记下…”'
      "
      @keydown.enter="enter"
    />
    <div class="sg-flex">
      <button class="sg-mode" :aria-pressed="!hub.recordMode" @click="switchMode(false)">
        <Sparkles />问一问
      </button>
      <button class="sg-mode" :aria-pressed="hub.recordMode" @click="switchMode(true)">
        <PenLine />记一条
      </button>
      <div class="sg-grow" />
      <span class="sg-help">Enter {{ hub.recordMode ? '整理' : '发送' }}</span>
      <button
        class="sg-send"
        :disabled="hub.busy"
        :aria-label="hub.recordMode ? '预览记录' : '发送'"
        @click="send"
      >
        <ArrowRight v-if="hub.recordMode" /><ArrowUp v-else />
      </button>
    </div>
  </div>
</template>
