<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'

const tools = ref<any[]>([])
onMounted(async () => {
  tools.value = await api('/api/tools')
})
</script>

<template>
  <div class="topbar">
    <div>
      <h1>工具契约</h1>
      <p class="muted">登记不等于可用。未探测显示未知。模拟工具永不产生实车结论。</p>
    </div>
  </div>
  <section class="card">
    <table>
      <thead>
        <tr><th>工具</th><th>版本</th><th>输入</th><th>失败语义</th><th>探测</th><th>模拟</th></tr>
      </thead>
      <tbody>
        <tr v-for="item in tools" :key="item.name">
          <td>{{ item.name }}</td>
          <td>{{ item.version }}</td>
          <td>{{ item.inputs }}</td>
          <td>{{ item.failure_semantics }}</td>
          <td>{{ item.probed ? (item.available ? '可用' : '不可用') : '未知' }}</td>
          <td>{{ item.simulated ? '是' : '否' }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
