<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'

const connectors = ref<any[]>([])
const outbox = ref<any[]>([])
const backups = ref<any[]>([])
const notice = ref('')
const error = ref('')

async function load() {
  connectors.value = await api('/api/connectors')
  outbox.value = await api('/api/outbox')
  if (session.user?.role === 'platform' || session.user?.role === 'reviewer') {
    backups.value = await api('/api/backups')
  }
}

onMounted(load)

async function readOne(code: string) {
  error.value = ''
  try {
    const result = await api<any>(`/api/connectors/${code}/read`, {
      method: 'POST',
      body: JSON.stringify({ decision_code: 'DEC-018' }),
    })
    notice.value = `${code}：${result.status}${result.note ? ' · ' + result.note : ''}`
    await load()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '读取失败'
  }
}

async function runWorker() {
  const result = await api<any>('/api/outbox', { method: 'POST', body: '{}' })
  notice.value = `队列处理 ${result.processed} 条，剩余 ${result.pending} 条`
  await load()
}

async function makeBackup() {
  const result = await api<any>('/api/backups', { method: 'POST', body: '{}' })
  notice.value = `已生成备份 ${result.code}`
  await load()
}

async function restore(code: string) {
  const result = await api<any>(`/api/backups/${code}/restore`, { method: 'POST', body: '{}' })
  notice.value = `已恢复 ${result.restored_decisions} 份档案，跳过已撤权授予 ${result.skipped_revoked_grants} 条`
  await load()
}
</script>

<template>
  <div class="topbar">
    <div>
      <h1>平台运行</h1>
      <p class="muted">来源连接器、待处理事件和恢复演练。来源离线时保持未读取，不补默认值。</p>
    </div>
  </div>
  <p v-if="notice" class="muted">{{ notice }}</p>
  <p v-if="error" class="error">{{ error }}</p>
  <section class="card" style="margin-bottom:16px">
    <h2>来源连接器</h2>
    <table>
      <thead><tr><th>连接器</th><th>状态</th><th>缺口</th><th></th></tr></thead>
      <tbody>
        <tr v-for="item in connectors" :key="item.code">
          <td>{{ item.name }}<div class="muted">{{ item.export_path.split('/').pop() }}</div></td>
          <td>{{ item.last_status }}</td>
          <td>{{ item.missing_fields || item.last_error || '无' }}</td>
          <td><button class="btn secondary" @click="readOne(item.code)">读取导出</button></td>
        </tr>
      </tbody>
    </table>
  </section>
  <section class="card" style="margin-bottom:16px">
    <div class="row"><h2>工作队列</h2><button class="btn" @click="runWorker">处理待发事件</button></div>
    <table>
      <thead><tr><th>事件号</th><th>类型</th><th>已处理</th><th>尝试</th></tr></thead>
      <tbody>
        <tr v-for="item in outbox" :key="item.event_no">
          <td>{{ item.event_no }}</td>
          <td>{{ item.kind }}</td>
          <td>{{ item.processed ? '是' : '否' }}</td>
          <td>{{ item.attempts }}</td>
        </tr>
      </tbody>
    </table>
  </section>
  <section class="card" v-if="session.user?.role === 'platform' || session.user?.role === 'reviewer'">
    <div class="row"><h2>恢复演练</h2><button class="btn" v-if="session.user?.role === 'platform'" @click="makeBackup">生成备份</button></div>
    <table>
      <thead><tr><th>备份</th><th>档案数</th><th>恢复时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="item in backups" :key="item.code">
          <td>{{ item.code }}</td>
          <td>{{ item.decisions }}</td>
          <td>{{ item.restored_at || '未恢复' }}</td>
          <td><button class="btn secondary" v-if="session.user?.role === 'platform'" @click="restore(item.code)">恢复</button></td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
