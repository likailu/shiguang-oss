<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { repository } from '../data/repository'
const key = ref(''),
  enabled = ref(false),
  configured = ref(false),
  busy = ref(false),
  message = ref(''),
  ready = ref(false)
onMounted(async () => {
  try {
    const value = await repository.vision()
    enabled.value = value.enabled
    configured.value = value.configured
    ready.value = true
  } catch {
    message.value = '无法读取识别配置'
  }
})
function receipt() {
  const canvas = document.createElement('canvas')
  canvas.width = 720
  canvas.height = 280
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = 'white'
  ctx.fillRect(0, 0, 720, 280)
  ctx.fillStyle = 'black'
  ctx.font = 'bold 36px sans-serif'
  ctx.fillText('拾光 · 测试收据', 40, 66)
  ctx.fillText('订单号  SG827315', 40, 144)
  ctx.fillText('实付金额  ¥36.50', 40, 222)
  return canvas.toDataURL('image/png').split(',')[1]
}
async function apply(test = false, forget = false) {
  if (busy.value) return
  if (forget && !confirm('清除保存的密钥并关闭云端识别？')) return
  busy.value = true
  message.value = test ? '正在测试连接…' : '正在保存…'
  try {
    const result = await repository.configure({
      key: key.value.trim(),
      enabled: enabled.value,
      test,
      sample: test ? receipt() : '',
      forget,
    })
    if (test) {
      message.value = 'DeepSeek 识别通过 · SG827315 · ¥36.50'
      return
    }
    key.value = ''
    enabled.value = result.enabled
    configured.value = result.configured
    message.value = enabled.value ? '已启用 DeepSeek 识别' : '已切换为本机识别'
  } catch (e) {
    message.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <form @submit.prevent="apply()">
    <div class="sg-box">
      <strong>图片与扫描件识别</strong>
      <p class="sg-note">
        启用后，非敏感记录的新图片和 PDF 扫描页会发送至 DeepSeek
        Flash，可能产生费用。文字型页面直接在本机读取。历史附件仅在你点击识别时处理。
      </p>
      <p class="sg-note">敏感记录仅在本机识别。未启用或调用失败时使用 Mac 本机识别。助手问答继续使用本地规则。</p>
    </div>
    <label class="setting-row"
      >优先使用 DeepSeek<input type="checkbox" v-model="enabled" :disabled="busy || !ready"
    /></label>
    <label class="sg-label"
      >DeepSeek API Key<input
        type="password"
        class="sg-field"
        v-model="key"
        maxlength="512"
        autocomplete="new-password"
        spellcheck="false"
        :placeholder="configured ? '已配置，留空保持不变' : '输入 API Key'"
    /></label>
    <p class="sg-note">
      密钥保存为本机私有文件，未加密，不随备份导出。测试时会发送一张合成收据，并核对单号和实付金额。启用时发送一条短消息。两者都可能产生少量费用。
    </p>
    <div role="status" class="sg-note">{{ message }}</div>
    <div class="sg-foot" style="flex-wrap: wrap">
      <button
        type="button"
        v-if="configured"
        class="sg-link sg-danger"
        @click="apply(false, true)"
        :disabled="busy"
      >
        清除本机密钥
      </button>
      <button type="button" class="sg-secondary" :disabled="busy || !ready" @click="apply(true)">
        测试图片识别
      </button>
      <button class="sg-primary" :disabled="busy || !ready">保存配置</button>
    </div>
  </form>
</template>
