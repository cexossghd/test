<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()
const decisions = ref<any[]>([])
const error = ref('')
const form = reactive({
  title: '双车共享站点机会',
  question: '两台机器人共用一个补给站，能否承诺四小时内完成？',
  customer_quote: '销售问：能否承诺四小时内完成？',
  window_minutes: 240,
  site_code: 'night-hub',
  path: 'queue',
  site_category: '共享站点',
  candidate_model: '50-disk',
  data_scope: '授权范围内的工作档案',
  handover_minutes: 240,
})

async function load() {
  decisions.value = await api('/api/decisions')
}

onMounted(load)

async function create() {
  error.value = ''
  try {
    const created = await api<any>('/api/decisions', {
      method: 'POST',
      body: JSON.stringify({
        ...form,
        demo_sample: false,
        data_scope: '授权范围内的工作档案',
        assumptions: [
          { text: '允许排队', value: '是', source: 'estimate', note: '待现场确认' },
          { text: '占站时长', value: '20', unit: '分钟', source: 'estimate', note: '估计值' },
        ],
      }),
    })
    router.push(`/decisions/${created.code}`)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '创建失败'
  }
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>机会与方案</h1>
      <p class="muted">从站点约束或客户原话建立机会。即使选择不开发，也能完成决定并安排复核。</p>
    </div>
  </div>
  <div class="grid-2">
    <section class="card stack">
      <h2>从空工作区建档</h2>
      <label>标题<input v-model="form.title" /></label>
      <label>客户问题<textarea v-model="form.question" rows="3" /></label>
      <label>客户原话<textarea v-model="form.customer_quote" rows="2" /></label>
      <label>时窗（分钟）<input v-model.number="form.window_minutes" type="number" /></label>
      <label>交班时间（分钟）<input v-model.number="form.handover_minutes" type="number" /></label>
      <label>站点类别<input v-model="form.site_category" /></label>
      <label>候选机型<input v-model="form.candidate_model" /></label>
      <label>资料使用范围<input v-model="form.data_scope" /></label>
      <label>办理路径
        <select v-model="form.path">
          <option value="queue">双车共享站排程</option>
          <option value="m6">M6 硬件变化</option>
          <option value="night">夜班补扫调查</option>
        </select>
      </label>
      <p v-if="error" class="error">{{ error }}</p>
      <button class="btn" @click="create">创建决策档案</button>
      <p class="footer-note">新建后自动分配决策号，不需要外部工单。资料不足只保存草案，不会出现已批准标识。</p>
    </section>
    <section class="card">
      <h2>已有档案</h2>
      <table>
        <thead><tr><th>编号</th><th>问题</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="item in decisions" :key="item.code">
            <td><router-link :to="`/decisions/${item.code}`">{{ item.code }}</router-link></td>
            <td>{{ item.title }}</td>
            <td><span class="pill">{{ item.status_label }}</span></td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
