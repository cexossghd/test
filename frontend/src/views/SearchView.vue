<script setup lang="ts">
import { ref } from 'vue'
import { api } from '../api'

const q = ref('DEC-017')
const hits = ref<any[]>([])

async function search() {
  hits.value = await api(`/api/search?q=${encodeURIComponent(q.value)}`)
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>档案检索</h1>
      <p class="muted">Web、命令行和深链接找回同一档案号。关闭任何一个入口，其他入口仍能继续办理。</p>
    </div>
  </div>
  <div class="card stack">
    <div class="row">
      <input v-model="q" placeholder="输入 DEC-017 或 WORK 编号" />
      <button class="btn" @click="search">检索</button>
    </div>
    <article v-for="hit in hits" :key="hit.code">
      <router-link :to="hit.href">{{ hit.code }} · {{ hit.title }}</router-link>
    </article>
  </div>
</template>
