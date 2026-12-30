<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { sections } from '../router'
import { useCatalog } from '../stores/catalog'
import { useTasks } from '../stores/tasks'
import { useDataset } from '../stores/dataset'
import BackendWorkbench from './BackendWorkbench.vue'
import BackendResults from './BackendResults.vue'
import ModelSettings from '../components/ModelSettings.vue'
import { useConnection } from '../stores/connection'
import '../styles/backend.css'

const catalog = useCatalog()
const connection = useConnection()
const route = useRoute()
const TeamDiagnosis = defineAsyncComponent(() => import('./TeamDiagnosis.vue'))
const section = computed(() => sections.find(item => item.path === route.path))
const tasks = useTasks()
const dataset = useDataset()
// A hard reload on /reports must finish the initial route change before starting SSE replay.
void Promise.all([catalog.refresh(), useRouter().isReady()]).then(() => tasks.restore())
window.addEventListener('pagehide', tasks.pause)
watch(() => route.path, () => {
  if (tasks.channel && ['connecting', 'live', 'retry'].includes(tasks.channel)) tasks.pause()
})
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', tasks.pause)
  catalog.stop()
  tasks.pause()
  if (dataset.active) {
    dataset.reset()
    dataset.active = false
  }
})
</script>

<template>
  <div class="remote">
    <TeamDiagnosis v-if="route.query.source === 'b' && ['/profile', '/diagnosis'].includes(route.path)" />
    <BackendResults v-else-if="section" :key="section.path" :section="section" />
    <BackendWorkbench v-else />
    <ModelSettings v-if="connection.settingsOpen" />
  </div>
</template>
