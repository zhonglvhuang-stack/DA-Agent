import { createApp } from 'vue'
import { createPinia } from 'pinia'
import 'element-plus/es/components/base/style/css'
import 'element-plus/es/components/select/style/css'
import './styles/base.css'
import './styles/results.css'
import App from './App.vue'
import router from './router'

createApp(App).use(createPinia()).use(router).mount('#app')
