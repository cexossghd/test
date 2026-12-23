<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, type Persona } from '../api'
import { loginAs } from '../session'

const personas = ref<Persona[]>([])
const error = ref('')
const router = useRouter()
const form = reactive({ username: 'linxiao', password: '' })

onMounted(async () => {
  personas.value = await api<Persona[]>('/api/auth/personas')
})

async function enter() {
  error.value = ''
  try {
    await loginAs(form.username, form.password)
    router.push('/')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败'
  }
}
</script>

<template>
  <div class="login">
    <div class="login-panel stack">
      <div>
        <div class="brand" style="color:#102f42"><i></i> FIELDLINE / STUDIO</div>
        <h1>产品决策与工程协作空间</h1>
        <p class="muted">使用组织账号登录。产品承诺、工程授权和独立评价分开，不依赖旧门户或外部工单。</p>
      </div>
      <form class="card stack" @submit.prevent="enter">
        <label>账号<input v-model="form.username" autocomplete="username" /></label>
        <label>口令<input v-model="form.password" type="password" autocomplete="current-password" /></label>
        <p v-if="error" class="error">{{ error }}</p>
        <button class="btn" type="submit">登录</button>
      </form>
      <div class="grid-3">
        <button v-for="person in personas" :key="person.username" class="persona" type="button" @click="form.username = person.username">
          <strong>{{ person.display_name }}</strong>
          <div class="muted">{{ person.username }} · {{ person.title }}</div>
          <div class="pill">{{ person.role_label }}</div>
        </button>
      </div>
    </div>
  </div>
</template>
