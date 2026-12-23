<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api'

type Item = {
  code: string
  title: string
  object: string
  value: string
  blocker: string
  next_actor: string
  href: string
}

const inbox = ref<{ needs_decision: Item[]; waiting_facts: Item[]; due_review: Item[] }>({
  needs_decision: [],
  waiting_facts: [],
  due_review: [],
})

onMounted(async () => {
  inbox.value = await api('/api/inbox')
})
</script>

<template>
  <div class="topbar">
    <div>
      <h1>需要处理的决定</h1>
      <p class="muted">首页按当前责任列出待决、待补事实和到期复查。每项都能看到对象、价值、阻塞原因和下一个有权行动的人。</p>
    </div>
    <router-link class="btn" to="/opportunities">新建机会</router-link>
  </div>
  <div class="grid-3">
    <section class="card">
      <h2>需要我决定</h2>
      <div v-if="!inbox.needs_decision.length" class="muted">当前没有待你签认的事项。</div>
      <article v-for="item in inbox.needs_decision" :key="item.code + item.title" class="stack" style="margin-bottom:14px">
        <router-link :to="item.href"><strong>{{ item.code }}</strong> {{ item.title }}</router-link>
        <div>{{ item.object }}</div>
        <div class="muted">价值：{{ item.value }}</div>
        <div class="muted">阻塞：{{ item.blocker }}</div>
        <div class="pill">下一步：{{ item.next_actor }}</div>
      </article>
    </section>
    <section class="card">
      <h2>等待外部事实</h2>
      <div v-if="!inbox.waiting_facts.length" class="muted">没有未读取来源。</div>
      <article v-for="item in inbox.waiting_facts" :key="item.code" class="stack" style="margin-bottom:14px">
        <router-link :to="item.href"><strong>{{ item.code }}</strong> {{ item.title }}</router-link>
        <div class="muted">阻塞：{{ item.blocker }}</div>
        <div class="pill warn">下一步：{{ item.next_actor }}</div>
      </article>
    </section>
    <section class="card">
      <h2>到期复查</h2>
      <div v-if="!inbox.due_review.length" class="muted">没有到期回访。</div>
      <article v-for="item in inbox.due_review" :key="item.code + item.object" class="stack" style="margin-bottom:14px">
        <router-link :to="item.href"><strong>{{ item.code }}</strong> {{ item.title }}</router-link>
        <div>{{ item.object }}</div>
        <div class="pill blue">复核人：{{ item.next_actor }}</div>
      </article>
    </section>
  </div>
</template>
