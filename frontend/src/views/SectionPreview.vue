<script setup lang="ts">
import { ref } from 'vue'
import { ArrowLeft } from '@lucide/vue'
import type { sections } from '../router'
import PageHeading from '../components/PageHeading.vue'
import { useWorkbench } from '../stores/workbench'

const props = defineProps<{ section: typeof sections[number] }>()
const selected = ref(props.section.tabs[0])
const workbench = useWorkbench()
</script>

<template>
  <PageHeading :title="section.title" :description="section.description" />
  <section class="card">
    <div class="switcher" role="group" :aria-label="section.title">
      <button v-for="tab in section.tabs" :key="tab"
        :aria-pressed="selected === tab" @click="selected = tab">{{ tab }}</button>
    </div>
    <div class="empty">
      <div class="symbol"><component :is="section.icon" :size="36" /></div>
      <h2>{{ selected }}暂未开放</h2>
      <p>当前案例为「{{ workbench.dataset }}」。接入后端后，可在这里查看治理结果。</p>
      <RouterLink to="/" class="secondary"><ArrowLeft :size="16" />返回工作台</RouterLink>
    </div>
  </section>
</template>

<style scoped>
.switcher { display: flex; gap: clamp(14px, 3vw, 40px); border-bottom: 1px solid var(--line); }
.switcher button { padding: 0 0 15px; border-bottom: 3px solid transparent; color: var(--muted); font-size: clamp(13px, 2vw, 15px); }
.switcher button[aria-pressed=true] { border-color: var(--blue); color: var(--blue); font-weight: 600; }
.empty { display: flex; flex-direction: column; align-items: center; padding: 10vh 0; text-align: center; }
.symbol { width: 80px; height: 80px; border-radius: 25px; color: var(--blue); background: #eef4ff; display: grid; place-items: center; margin-bottom: 22px; }
p { line-height: 1.75; color: var(--muted); margin: 12px 0 26px; }
</style>
