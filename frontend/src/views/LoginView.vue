<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, type Persona } from '../api'
import { loginAs } from '../session'

const personas = ref<Persona[]>([])
const error = ref('')
const router = useRouter()

onMounted(async () => {
  personas.value = await api<Persona[]>('/api/auth/personas')
})

async function enter(username: string) {
  error.value = ''
  try {
    await loginAs(username)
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
        <h1>独立产品决策与工程协作空间</h1>
        <p class="muted">选择受限测试身份进入。产品承诺、工程授权和独立评价分开，不依赖旧门户或外部工单。</p>
      </div>
      <p v-if="error" class="error">{{ error }}</p>
      <div class="grid-3">
        <button v-for="person in personas" :key="person.username" class="persona" @click="enter(person.username)">
          <strong>{{ person.display_name }}</strong>
          <div class="muted">{{ person.title }}</div>
          <div class="pill">{{ person.role_label }}</div>
        </button>
      </div>
    </div>
  </div>
</template>
