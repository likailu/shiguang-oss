import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import Assistant from './views/Assistant.vue'
import Library from './views/Library.vue'
import './style.css'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'home', component: Assistant },
    { path: '/chat/:id', name: 'chat', component: Assistant },
    { path: '/history', name: 'history', component: Assistant },
    ...['library', 'timeline', 'stars'].map((name) => ({ path: '/' + name, name, component: Library })),
    { path: '/dossiers/:key?', name: 'dossiers', component: () => import('./views/Dossiers.vue') },
    { path: '/inbox', name: 'inbox', component: () => import('./views/Inbox.vue') },
    { path: '/files', name: 'files', component: () => import('./views/Files.vue') },
    { path: '/insights', name: 'insights', component: () => import('./views/Insights.vue') },
    { path: '/settings/:section?', name: 'settings', component: () => import('./views/Settings.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from, saved) {
    if (to.path === from.path) return false
    return saved ?? { top: 0 }
  },
})
createApp(App).use(createPinia()).use(router).mount('#app')
