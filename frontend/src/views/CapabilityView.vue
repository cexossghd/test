<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'

const items = ref<any[]>([])
onMounted(async () => {
  items.value = await api('/api/capabilities')
})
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
  </section>
</template>
