<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'

const decisions = ref<any[]>([])
const forbidden = ref('')

onMounted(async () => {
  decisions.value = await api('/api/decisions')
})

async function deny(action: string) {
  try {
    await api(`/api/forbidden/${action}`, { method: 'POST', body: '{}' })
  } catch (err) {
    forbidden.value = err instanceof Error ? err.message : '已拒绝'
  }
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>工程变更</h1>
      <p class="muted">工作台呈现候选差异、影响范围和待决点。研发仍在隔离环境交付可回退候选，不写回调度系统。</p>
    </div>
  </div>
  <div class="grid-2">
    <section class="card">
      <h2>从档案进入变更</h2>
      <article v-for="item in decisions" :key="item.code" class="stack" style="margin-bottom:12px">
        <router-link :to="`/decisions/${item.code}`"><strong>{{ item.code }}</strong> {{ item.title }}</router-link>
        <div class="muted">{{ item.question }}</div>
      </article>
    </section>
    <section class="card stack">
      <h2>首期禁止动作</h2>
      <p class="muted">无权限的写回、控车、改判据与发布必须被拒绝并留痕。</p>
      <div class="row">
        <button class="btn secondary" @click="deny('writeback')">尝试写回</button>
        <button class="btn secondary" @click="deny('control_vehicle')">尝试控车</button>
        <button class="btn secondary" @click="deny('change_rule')">尝试改判据</button>
        <button class="btn secondary" @click="deny('publish')">尝试发布</button>
      </div>
      <p v-if="forbidden" class="error">{{ forbidden }}</p>
    </section>
  </div>
</template>
