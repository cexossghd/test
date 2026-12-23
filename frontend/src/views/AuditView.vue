<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'

const rows = ref<any[]>([])
const error = ref('')

onMounted(async () => {
  try {
    rows.value = await api('/api/audit')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '无法读取审计'
  }
})
</script>

<template>
  <div class="topbar">
    <div>
      <h1>审计导出</h1>
      <p class="muted">登录、建档、拒绝动作、撤权和导出都会留痕。轨迹本身不自动构成业务证据。</p>
    </div>
  </div>
  <p v-if="error" class="error">{{ error }}</p>
  <section class="card">
    <table>
      <thead><tr><th>时间</th><th>人</th><th>动作</th><th>对象</th></tr></thead>
      <tbody>
        <tr v-for="(row, index) in rows" :key="index">
          <td>{{ row.created_at }}</td>
          <td>{{ row.actor }}</td>
          <td>{{ row.action }}</td>
          <td>{{ row.object_code }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
