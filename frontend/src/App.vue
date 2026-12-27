<script setup lang="ts">
import { defineAsyncComponent, watch } from 'vue'
import AppLayout from './layouts/AppLayout.vue'
import { useConnection } from './stores/connection'
import { useWorkbench } from './stores/workbench'

const BackendWorkspace = import.meta.env.MODE === 'offline' ? null
  : defineAsyncComponent(() => import('./views/BackendWorkspace.vue'))
const connection = useConnection()
const workbench = useWorkbench()
watch(() => connection.online, online => {
  if (!online && !workbench.cases.length) void workbench.loadCases()
  if (online && workbench.busy) workbench.end()
}, { immediate: true })
</script>

<template>
  <AppLayout>
    <BackendWorkspace v-if="connection.online && BackendWorkspace" />
    <div v-else-if="workbench.catalogError" class="card feedback" role="alert">
      <p>{{ workbench.catalogError }}</p>
      <button class="secondary" @click="workbench.loadCases()">重新加载</button>
    </div>
    <p v-else-if="!workbench.cases.length" class="feedback" role="status">正在读取本地案例…</p>
    <RouterView v-else :key="$route.path" />
  </AppLayout>
</template>
