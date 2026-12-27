<script setup lang="ts">
import { computed, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { sections } from '../router'
import { useCatalog } from '../stores/catalog'
import { useTasks } from '../stores/tasks'
import BackendWorkbench from './BackendWorkbench.vue'
import BackendResults from './BackendResults.vue'
import ModelSettings from '../components/ModelSettings.vue'
import { useConnection } from '../stores/connection'
import '../styles/backend.css'

const catalog = useCatalog()
const connection = useConnection()
const route = useRoute()
const section = computed(() => sections.find(item => item.path === route.path))
const tasks = useTasks()
void catalog.refresh()
onBeforeUnmount(() => {
  catalog.stop()
  tasks.pause()
})
</script>

<template>
  <div class="remote">
    <BackendResults v-if="section" :key="section.path" :section="section" />
    <BackendWorkbench v-else />
    <ModelSettings v-if="connection.settingsOpen" />
  </div>
</template>
