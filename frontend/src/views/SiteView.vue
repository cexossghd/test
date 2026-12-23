<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { session } from '../session'

const route = useRoute()
const sites = ref<any[]>([])
const detail = ref<any>(null)
const error = ref('')
const observeForm = ref({ metric: 'dock_occupy', value: '', unit: '分钟', method: '现场记录', missing_reason: '' })

async function load() {
  sites.value = await api('/api/sites')
  const code = String(route.params.code || sites.value[0]?.code || '')
  if (!code) return
  try {
    detail.value = await api(`/api/sites/${code}`)
  } catch (err) {
    detail.value = null
    error.value = err instanceof Error ? err.message : '无法读取站点'
  }
}

onMounted(load)

async function observe() {
  if (!detail.value) return
  await api(`/api/sites/${detail.value.code}/observe`, {
    method: 'POST',
    body: JSON.stringify(observeForm.value),
  })
  await load()
}

async function revoke() {
  if (!detail.value) return
  await api(`/api/sites/${detail.value.code}/revoke`, { method: 'POST', body: '{}' })
  await load()
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>站点与结果</h1>
      <p class="muted">按实际部署批次查看履约。不能确定装机身份的记录单列。旧装机和新候选分组。</p>
    </div>
  </div>
  <p v-if="error" class="error">{{ error }}</p>
  <div class="grid-2">
    <section class="card">
      <h2>站点</h2>
      <article v-for="site in sites" :key="site.code" class="stack" style="margin-bottom:10px">
        <router-link :to="`/sites/${site.code}`"><strong>{{ site.name }}</strong></router-link>
        <div class="muted">{{ site.notes }}</div>
      </article>
    </section>
    <section v-if="detail" class="card stack">
      <h2>{{ detail.name }}</h2>
      <table>
        <thead><tr><th>批次</th><th>分组</th><th>机器人</th><th>身份</th></tr></thead>
        <tbody>
          <tr v-for="item in detail.deployments" :key="item.batch">
            <td>{{ item.batch }}</td>
            <td>{{ item.group }}</td>
            <td>{{ item.robot }}</td>
            <td>{{ item.identity_confirmed ? '已确认' : '装机身份未知' }}</td>
          </tr>
        </tbody>
      </table>
      <h3>观察</h3>
      <p v-for="item in detail.observations" :key="item.metric + item.event_time">
        {{ item.metric }} · {{ item.value || '缺失' }} {{ item.unit }} · {{ item.missing_reason || item.method }}
      </p>
      <div v-if="session.user?.role === 'delivery'" class="stack">
        <h3>提交现场观察</h3>
        <input v-model="observeForm.metric" placeholder="指标" />
        <input v-model="observeForm.value" placeholder="数值，缺失则留空" />
        <input v-model="observeForm.missing_reason" placeholder="缺失原因" />
        <button class="btn" @click="observe">记录观察</button>
      </div>
      <button v-if="session.user?.role === 'platform' || session.user?.role === 'product_manager'" class="btn warn" @click="revoke">撤销站点授权</button>
    </section>
  </div>
</template>
