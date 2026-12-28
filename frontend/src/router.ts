import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from './stores/auth'
import LoginView from './views/LoginView.vue'
import DashboardView from './views/DashboardView.vue'
import VideoWallView from './views/VideoWallView.vue'
import StreamsView from './views/StreamsView.vue'
import AnnouncementsView from './views/AnnouncementsView.vue'
import AutomationsView from './views/AutomationsView.vue'
import IntegrationsView from './views/IntegrationsView.vue'
import SecurityView from './views/SecurityView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/', component: DashboardView },
    { path: '/videowall', component: VideoWallView },
    { path: '/streams', component: StreamsView },
    { path: '/announcements', component: AnnouncementsView },
    { path: '/automations', component: AutomationsView },
    { path: '/integrations', component: IntegrationsView },
    { path: '/security', component: SecurityView },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.checked) {
    await auth.fetchMe()
  }
  if (!to.meta.public && !auth.user) {
    return '/login'
  }
  if (to.path === '/login' && auth.user) {
    return '/'
  }
})

export default router
