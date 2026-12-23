<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { session } from '../session'

const route = useRoute()
const dossier = ref<any>(null)
const tab = ref('options')
const error = ref('')
const notice = ref('')
const occupy = ref(20)
const importText = ref('{\n  "kind": "queue"\n}')
const economics = reactive({
  customer_labor_saved: 0,
  customer_loss_avoided: 0,
  customer_new_cost: 0,
  company_margin: 0,
  company_avoided_service: 0,
  company_new_cost: 0,
  fixed_investment: 0,
  payback_months: 12,
})
const recordForm = reactive({
  option_id: 0,
  outcome: 'no_dev',
  rationale: '先核对现有排程能否表达优先顺序，再采集占站时长分布。没有这些资料时先报价前勘察。',
})

const code = computed(() => String(route.params.code))

async function load() {
  dossier.value = await api(`/api/decisions/${code.value}`)
  const occupyAssumption = dossier.value.assumptions.find((item: any) => item.text.includes('占站'))
  occupy.value = Number(occupyAssumption?.value || 20)
  if (!recordForm.option_id && dossier.value.options[1]) {
    recordForm.option_id = dossier.value.options[1].id
  }
  if (dossier.value.economics) {
    Object.assign(economics, dossier.value.economics)
  }
}

onMounted(load)

async function run(action: () => Promise<void>) {
  error.value = ''
  notice.value = ''
  try {
    await action()
    await load()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '操作失败'
  }
}

function compare() {
  return run(async () => {
    await api(`/api/decisions/${code.value}/compare`, { method: 'POST', body: '{}' })
    notice.value = '已按同一口径重算方案。口径不一致时不做自动排名。'
  })
}

function revise() {
  return run(async () => {
    await api(`/api/decisions/${code.value}/revise`, {
      method: 'POST',
      body: JSON.stringify({ occupy: occupy.value, reason: '修改占站时长后重算' }),
    })
    notice.value = '输入已修订，旧确认对新范围无效。'
  })
}

function record() {
  return run(async () => {
    await api(`/api/decisions/${code.value}/record`, {
      method: 'POST',
      body: JSON.stringify({
        ...recordForm,
        revision: dossier.value.revision,
        reject_others: true,
        reject_reason: '当前证据不足以支持该路径的对外承诺。',
      }),
    })
    notice.value = '经营决定已记录。这不是发布或设备许可。'
  })
}

function openWork() {
  return run(async () => {
    const work = await api<any>('/api/works', {
      method: 'POST',
      body: JSON.stringify({
        decision_code: code.value,
        idempotency_key: `${code.value}-queue-${dossier.value.revision}`,
        mode: 'engineering',
        title: dossier.value.path === 'm6' ? 'M6 配置差异检查器' : dossier.value.path === 'night' ? '夜班补扫调查' : '离线排队分析器',
        purpose: '隔离执行当前路径的只读分析，不写回外部系统。',
      }),
    })
    notice.value = `已开立 ${work.code}`
  })
}

function runWork(workCode: string) {
  return run(async () => {
    await api(`/api/works/${workCode}/run`, { method: 'POST', body: '{}' })
    notice.value = '隔离执行已返回。桩结果保持模拟标记。'
  })
}

function evaluate(workCode: string) {
  return run(async () => {
    await api(`/api/works/${workCode}/evaluate`, { method: 'POST', body: '{}' })
    notice.value = '独立复核已写入逐条结论。'
  })
}

function followUp(overturned: boolean) {
  return run(async () => {
    await api(`/api/decisions/${code.value}/follow-up`, {
      method: 'POST',
      body: JSON.stringify({
        result: overturned ? '现场占站波动使原名义余量不再成立。' : '现场仍缺抽检，维持先勘察。',
        overturned,
      }),
    })
  })
}

function saveEconomics() {
  return run(async () => {
    await api(`/api/decisions/${code.value}/economics`, {
      method: 'POST',
      body: JSON.stringify(economics),
    })
    notice.value = '经济性已按客户侧和公司侧分开核算。'
  })
}

function importSource() {
  return run(async () => {
    const payload = JSON.parse(importText.value)
    await api(`/api/decisions/${code.value}/import`, {
      method: 'POST',
      body: JSON.stringify({
        filename: `${dossier.value.path}-import.json`,
        kind: dossier.value.path,
        payload,
        system: '受控文件导入',
      }),
    })
    notice.value = '来源材料已导入，读取状态改为已读取。'
  })
}

function investigate() {
  return run(async () => {
    const payload = dossier.value.imports?.[0] ? JSON.parse(importText.value || '{}') : {}
    await api(`/api/decisions/${code.value}/investigate`, {
      method: 'POST',
      body: JSON.stringify({ kind: dossier.value.path, payload }),
    })
    notice.value = '调查结论已写入档案。'
  })
}

async function exportDossier() {
  const data = await api(`/api/decisions/${code.value}/export`)
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${code.value}.json`
  link.click()
}
</script>

<template>
  <div v-if="dossier">
    <div class="topbar">
      <div>
        <div class="row">
          <span class="pill">{{ dossier.code }}</span>
          <span class="pill blue">修订 {{ dossier.revision }}</span>
          <span class="pill" :class="{ warn: !dossier.approved_mark }">{{ dossier.approved_mark ? '已签认' : '草案 / 未批准' }}</span>
        </div>
        <h1>{{ dossier.title }}</h1>
        <p class="muted">{{ dossier.question }}</p>
      </div>
      <div class="row">
        <button class="btn secondary" @click="exportDossier">导出档案</button>
        <button class="btn" @click="compare">重算方案</button>
      </div>
    </div>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="notice" class="muted">{{ notice }}</p>

    <div class="grid-4">
      <div class="card"><div class="muted">A 先</div><div class="kpi">{{ dossier.queue.headline.a_first }} 分钟</div></div>
      <div class="card"><div class="muted">B 先</div><div class="kpi">{{ dossier.queue.headline.b_first }} 分钟</div></div>
      <div class="card"><div class="muted">双站</div><div class="kpi">{{ dossier.queue.headline.dual }} 分钟</div></div>
      <div class="card"><div class="muted">时窗</div><div class="kpi">{{ dossier.window_minutes }} 分钟</div></div>
    </div>

    <div class="tabs">
      <button :class="{ active: tab === 'options' }" @click="tab = 'options'">机会与方案</button>
      <button :class="{ active: tab === 'capability' }" @click="tab = 'capability'">产品能力</button>
      <button :class="{ active: tab === 'change' }" @click="tab = 'change'">工程变更</button>
      <button :class="{ active: tab === 'site' }" @click="tab = 'site'">站点与结果</button>
      <button :class="{ active: tab === 'handoff' }" @click="tab = 'handoff'">交接验收</button>
      <button :class="{ active: tab === 'econ' }" @click="tab = 'econ'">经济性</button>
      <button :class="{ active: tab === 'import' }" @click="tab = 'import'">来源导入</button>
    </div>

    <section v-if="tab === 'options'" class="stack">
      <div class="card stack">
        <h2>假设与来源</h2>
        <table>
          <thead><tr><th>假设</th><th>数值</th><th>来源</th><th>说明</th></tr></thead>
          <tbody>
            <tr v-for="item in dossier.assumptions" :key="item.id">
              <td>{{ item.text }}</td>
              <td>{{ item.value }} {{ item.unit }}</td>
              <td><span class="pill" :class="{ warn: item.source !== 'field' }">{{ item.source_label }}</span></td>
              <td>{{ item.note }}</td>
            </tr>
          </tbody>
        </table>
        <div class="row">
          <label style="width:180px">占站时长（分钟）<input v-model.number="occupy" type="number" /></label>
          <button class="btn secondary" @click="revise">修改并升修订</button>
        </div>
      </div>
      <div class="grid-2">
        <article v-for="option in dossier.options" :key="option.id" class="card">
          <div class="row"><span class="pill">{{ option.kind_label }}</span><span v-if="option.rejected" class="pill fail">未选</span></div>
          <h3>{{ option.title }}</h3>
          <p>{{ option.summary }}</p>
          <p v-if="option.finish_minutes">名义完成 {{ option.finish_minutes }} 分钟，余量 {{ option.slack_minutes }} 分钟</p>
          <p class="muted">{{ option.customer_side }}</p>
          <p class="muted">{{ option.company_side }}</p>
          <p class="muted">未知：{{ option.unknowns }}</p>
        </article>
      </div>
      <div class="card stack" v-if="session.user?.role === 'product_manager'">
        <h2>签认经营决定</h2>
        <select v-model.number="recordForm.option_id">
          <option v-for="option in dossier.options" :key="option.id" :value="option.id">{{ option.title }}</option>
        </select>
        <select v-model="recordForm.outcome">
          <option value="no_dev">不研发</option>
          <option value="defer">暂缓</option>
          <option value="pilot">限定试点</option>
          <option value="adopt">采用</option>
          <option value="reject">拒绝</option>
        </select>
        <textarea v-model="recordForm.rationale" rows="3" />
        <button class="btn" @click="record">记录决定并安排回访</button>
      </div>
      <div v-if="dossier.survey_plans?.length" class="card">
        <h2>勘察计划</h2>
        <ul>
          <li v-for="plan in dossier.survey_plans" :key="plan.review_on">
            回访 {{ plan.review_on }}：{{ plan.items.join('；') }}
          </li>
        </ul>
      </div>
      <div v-if="dossier.record" class="card">
        <h2>当前决定</h2>
        <p>{{ dossier.record.outcome_label }} · {{ dossier.record.rationale }}</p>
        <p>不能承诺：{{ dossier.record.cannot_promise }}</p>
        <p>下一笔信息：{{ dossier.record.next_information }}</p>
        <p>复核：{{ dossier.record.owner_name }} · {{ dossier.record.review_on }}</p>
      </div>
    </section>

    <section v-if="tab === 'capability'" class="card">
      <h2>来源与读取状态</h2>
      <table>
        <thead><tr><th>系统</th><th>定位</th><th>状态</th><th>缺口</th></tr></thead>
        <tbody>
          <tr v-for="item in dossier.sources" :key="item.locator">
            <td>{{ item.system }}</td>
            <td>{{ item.locator }}</td>
            <td>{{ item.read_status }}</td>
            <td>{{ item.missing_fields || item.note }}</td>
          </tr>
        </tbody>
      </table>
      <p class="footer-note">只能确认主干有调度代码时，显示“实现候选，实装未知”。产品负责人不能把资料升级为现场事实。</p>
      <router-link to="/capabilities">打开产品能力对照</router-link>
    </section>

    <section v-if="tab === 'change'" class="stack">
      <div class="row">
        <button class="btn" :disabled="dossier.works.length > 0" @click="openWork">
          {{ dossier.works.length ? '本修订已有工作委托' : '开立隔离工作' }}
        </button>
      </div>
      <article v-for="work in dossier.works" :key="work.code" class="card stack">
        <div class="row">
          <strong>{{ work.code }}</strong>
          <span class="pill">{{ work.mode_label }}</span>
          <span class="pill blue">执行 {{ work.execution_label }}</span>
          <span class="pill warn">资格 {{ work.eligibility_label }}</span>
        </div>
        <p>{{ work.purpose }}</p>
        <div class="row">
          <button class="btn secondary" @click="runWork(work.code)">运行 Harness</button>
          <button class="btn" v-if="session.user?.role === 'reviewer'" @click="evaluate(work.code)">独立裁决</button>
        </div>
        <p v-if="work.attempt_count" class="muted">当前显示最近一次执行的 3 条尝试，历史共 {{ work.attempt_count }} 条，不会被覆盖。</p>
        <table v-if="work.latest_attempts?.length">
          <thead><tr><th>尝试</th><th>工具</th><th>终态</th><th>模拟</th></tr></thead>
          <tbody>
            <tr v-for="attempt in work.latest_attempts" :key="attempt.number">
              <td>{{ attempt.number }}</td>
              <td>{{ attempt.tool }}</td>
              <td>{{ attempt.terminal_state }}</td>
              <td>{{ attempt.simulated ? '是' : '否' }}</td>
            </tr>
          </tbody>
        </table>
        <table v-if="work.verdicts.length">
          <thead><tr><th>条款</th><th>结论</th><th>理由</th></tr></thead>
          <tbody>
            <tr v-for="item in work.verdicts" :key="item.clause">
              <td>{{ item.clause }}</td>
              <td><span class="pill" :class="{ fail: item.result === 'fail', warn: item.result === 'unknown' }">{{ item.result_label }}</span></td>
              <td>{{ item.reason }}</td>
            </tr>
          </tbody>
        </table>
      </article>
    </section>

    <section v-if="tab === 'site'" class="card stack">
      <h2>现场差异</h2>
      <p>名义可行、服务时间波动未知、地面效果待抽检。</p>
      <div class="row">
        <button class="btn secondary" @click="followUp(false)">记录回访：维持原假设</button>
        <button class="btn warn" @click="followUp(true)">记录回访：推翻原假设</button>
      </div>
      <div v-for="item in dossier.follow_ups" :key="item.due_on">
        <p>{{ item.due_on }} · {{ item.question }}</p>
        <p class="muted">{{ item.result || '尚未回访' }}</p>
      </div>
      <router-link to="/sites/night-hub">查看站点部署批次</router-link>
    </section>

    <section v-if="tab === 'handoff'" class="card stack">
      <h2>换人接手只给档案编号</h2>
      <p><strong>原问题：</strong>{{ dossier.handoff.original_question }}</p>
      <p class="muted">只给档案编号时，接手人应能指出原问题、被否决方案、下一笔信息、不能承诺事项和复核安排。</p>
      <p><strong>被否决方案：</strong></p>
      <ul>
        <li v-for="item in dossier.handoff.rejected" :key="item.title">{{ item.title }} · {{ item.reason }}</li>
      </ul>
      <p><strong>下一笔钱买到什么信息：</strong>{{ dossier.handoff.next_information }}</p>
      <p><strong>还不能承诺：</strong>{{ dossier.handoff.cannot_promise }}</p>
      <p><strong>谁在何时复核：</strong>{{ dossier.handoff.reviewer }} · {{ dossier.handoff.review_on || '未安排' }}</p>
    </section>

    <section v-if="tab === 'econ'" class="card stack">
      <h2>客户侧与公司侧分开核算</h2>
      <div class="grid-2">
        <label>客户节省人工<input v-model.number="economics.customer_labor_saved" type="number" /></label>
        <label>客户损失减少<input v-model.number="economics.customer_loss_avoided" type="number" /></label>
        <label>客户新增成本<input v-model.number="economics.customer_new_cost" type="number" /></label>
        <label>公司增量毛利<input v-model.number="economics.company_margin" type="number" /></label>
        <label>公司可避免服务成本<input v-model.number="economics.company_avoided_service" type="number" /></label>
        <label>公司新增成本<input v-model.number="economics.company_new_cost" type="number" /></label>
        <label>固定投入<input v-model.number="economics.fixed_investment" type="number" /></label>
        <label>要求回收月数<input v-model.number="economics.payback_months" type="number" /></label>
      </div>
      <button class="btn" v-if="session.user?.role === 'product_manager'" @click="saveEconomics">保存核算</button>
      <div v-if="dossier.economics?.result">
        <p>客户侧月收益：{{ dossier.economics.result.customer_monthly }}</p>
        <p>公司侧月净贡献：{{ dossier.economics.result.company_monthly }}</p>
        <p>回收月份：{{ dossier.economics.result.company_payback_months ?? '净贡献不大于零，不给回收月份' }}</p>
        <p>达到回收所需同类站点：{{ dossier.economics.result.sites_needed ?? '不适用' }}</p>
      </div>
    </section>

    <section v-if="tab === 'import'" class="card stack">
      <h2>受控文件导入与调查</h2>
      <p class="muted">第一版以授权文件导入代替未接通的外部系统。导入后可按当前路径重算调查。</p>
      <textarea v-model="importText" rows="10" />
      <div class="row">
        <button class="btn" @click="importSource">导入 JSON</button>
        <button class="btn secondary" @click="investigate">按当前路径调查</button>
      </div>
      <table v-if="dossier.imports?.length">
        <thead><tr><th>文件</th><th>类型</th><th>校验</th></tr></thead>
        <tbody>
          <tr v-for="item in dossier.imports" :key="item.id">
            <td>{{ item.filename }}</td>
            <td>{{ item.kind }}</td>
            <td>{{ item.checksum.slice(0, 12) }}</td>
          </tr>
        </tbody>
      </table>
      <article v-for="item in dossier.investigations" :key="item.hypothesis + item.finding">
        <strong>{{ item.hypothesis }}</strong>
        <p>{{ item.finding }}</p>
      </article>
    </section>
  </div>
</template>
