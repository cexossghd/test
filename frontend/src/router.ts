import { createRouter, createWebHistory } from 'vue-router'
import { loadSession, session } from './session'
import LoginView from './views/LoginView.vue'
import HomeView from './views/HomeView.vue'
import OpportunityView from './views/OpportunityView.vue'
import DecisionView from './views/DecisionView.vue'
import CapabilityView from './views/CapabilityView.vue'
import ChangeView from './views/ChangeView.vue'
import SiteView from './views/SiteView.vue'
import SearchView from './views/SearchView.vue'
import AuditView from './views/AuditView.vue'
import ToolsView from './views/ToolsView.vue'
import G1View from './views/G1View.vue'
import PlatformView from './views/PlatformView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView },
    { path: '/', component: HomeView },
    { path: '/opportunities', component: OpportunityView },
    { path: '/decisions/:code', component: DecisionView },
    { path: '/capabilities', component: CapabilityView },
    { path: '/changes', component: ChangeView },
    { path: '/sites', component: SiteView },
    { path: '/sites/:code', component: SiteView },
    { path: '/search', component: SearchView },
    { path: '/audit', component: AuditView },
    { path: '/tools', component: ToolsView },
    { path: '/g1', component: G1View },
    { path: '/platform', component: PlatformView },
  ],
})

router.beforeEach(async (to) => {
  if (!session.ready) await loadSession()
  if (to.path !== '/login' && !session.user) return '/login'
  if (to.path === '/login' && session.user) return '/'
  return true
})

export default router
