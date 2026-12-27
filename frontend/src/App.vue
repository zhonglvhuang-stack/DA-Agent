<script setup lang="ts">
import AppLayout from './layouts/AppLayout.vue'
import { useWorkbench } from './stores/workbench'

const workbench = useWorkbench()
void workbench.loadCases()
</script>

<template>
  <AppLayout>
    <div v-if="workbench.catalogError" class="card feedback" role="alert">
      <p>{{ workbench.catalogError }}</p>
      <button class="secondary" @click="workbench.loadCases()">重新加载</button>
    </div>
    <p v-else-if="!workbench.cases.length" class="feedback" role="status">正在读取本地案例…</p>
    <RouterView v-else :key="$route.path" />
  </AppLayout>
</template>
