<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { logout, session } from './session'

const route = useRoute()
const router = useRouter()
const showShell = computed(() => route.path !== '/login' && !!session.user)

async function onLogout() {
  await logout()
  router.push('/login')
}
</script>

<template>
  <router-view v-if="!showShell" />
  <div v-else class="shell">
    <aside class="nav">
      <div class="brand"><i></i> FIELDLINE / STUDIO</div>
      <nav class="stack">
        <router-link to="/">今日待办</router-link>
        <router-link to="/opportunities">机会与方案</router-link>
        <router-link to="/capabilities">产品能力</router-link>
        <router-link to="/changes">工程变更</router-link>
        <router-link to="/sites">站点与结果</router-link>
        <router-link to="/search">档案检索</router-link>
        <router-link to="/tools">工具契约</router-link>
        <router-link to="/platform">平台运行</router-link>
        <router-link to="/g1">G1 验收</router-link>
        <router-link to="/audit">审计导出</router-link>
      </nav>
      <div class="who">
        <div>{{ session.user?.display_name }} · {{ session.user?.role_label }}</div>
        <div>商业清洁产品线</div>
        <button class="linkish" @click="onLogout">退出</button>
      </div>
    </aside>
    <main class="main">
      <div class="banner">当前环境使用本地组织账号。未接入的外部系统保持未读取。演算和样本数字不能对外承诺准时率、洗净率或无人交付。</div>
      <router-view />
    </main>
  </div>
</template>
