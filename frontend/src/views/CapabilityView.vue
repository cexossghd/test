<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'

const items = ref<any[]>([])
const decisions = ref<any[]>([])
const notice = ref('')
onMounted(async () => {
  items.value = await api('/api/capabilities')
  decisions.value = await api('/api/decisions')
})

async function confirm(capability: any, variant: any) {
  const decision = decisions.value[0]
  if (!decision) return
  await api(`/api/capabilities/${capability.code}/confirm`, {
    method: 'POST',
    body: JSON.stringify({
      decision_code: decision.code,
      variant_id: variant.id,
      spec_revision: capability.specs[0]?.revision || 'S0',
      scope_note: variant.code,
    }),
  })
  notice.value = `已把 ${capability.name} / ${variant.code} 绑定到 ${decision.code}`
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>产品能力</h1>
      <p class="muted">比较已承诺、设计中、已实装、已观察。四列可以不一致，差异就是待澄清项。</p>
    </div>
  </div>
  <section v-for="item in items" :key="item.code" class="card" style="margin-bottom:16px">
    <div class="row"><span class="pill">{{ item.family }}</span><h2>{{ item.name }}</h2></div>
    <p class="muted">{{ item.summary }}</p>
    <table>
      <thead>
        <tr><th>变体</th><th>已承诺</th><th>设计中</th><th>已实装</th><th>已观察</th></tr>
      </thead>
      <tbody>
        <tr v-for="variant in item.variants" :key="variant.id">
          <td>{{ variant.code }}<div class="muted">{{ variant.hardware }}</div></td>
          <td>{{ variant.promised.value }}</td>
          <td>{{ variant.designed.value }}</td>
          <td>{{ variant.installed.value }}</td>
          <td>{{ variant.observed.value }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="item.variants.some((variant: any) => variant.mismatch)" class="banner">四列不一致，已生成待澄清项。不能用营销型号代替适用条件。</p>
    <button
      v-if="session.user?.role === 'systems_engineer'"
      class="btn secondary"
      @click="confirm(item, item.variants[0])"
    >确认适用边界</button>
    <p v-if="notice" class="muted">{{ notice }}</p>
  </section>
</template>
