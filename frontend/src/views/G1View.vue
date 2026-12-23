<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'

const rows = ref<any[]>([])
const error = ref('')

async function load() {
  rows.value = await api('/api/g1')
}

onMounted(load)

async function run() {
  error.value = ''
  try {
    rows.value = await api('/api/g1', { method: 'POST', body: '{}' })
  } catch (err) {
    error.value = err instanceof Error ? err.message : '无法执行验收'
  }
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>G1 验收</h1>
      <p class="muted">必验不通过或未验证均不签 G1。样本办理和真实业务试运行分别记录。</p>
    </div>
    <button class="btn" v-if="session.user?.role === 'reviewer' || session.user?.role === 'platform'" @click="run">执行可重复检查</button>
  </div>
  <p v-if="error" class="error">{{ error }}</p>
  <section class="card">
    <table>
      <thead><tr><th>编号</th><th>条款</th><th>预期</th><th>结果</th><th>证据</th></tr></thead>
      <tbody>
        <tr v-for="item in rows" :key="item.code">
          <td>{{ item.code }}</td>
          <td>{{ item.title }}</td>
          <td>{{ item.expected }}</td>
          <td><span class="pill" :class="{ fail: item.result === 'fail', warn: item.result === 'unverified' }">{{ item.result }}</span></td>
          <td>{{ item.evidence }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
