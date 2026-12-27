<script setup lang="ts">
defineProps<{ title: string, description: string }>()
</script>

<template>
  <div class="heading">
    <h1>{{ title }}</h1>
    <p>{{ description }}</p>
  </div>
</template>

<style scoped>
.heading {
  display: flex; flex-direction: column; justify-content: center;
  position: relative; min-height: 134px; padding: 24px 0; isolation: isolate;
}
.heading::after {
  content: ''; position: absolute; inset: 0 -16px 0 auto; width: 53%; z-index: -1;
  background: url('../assets/data-stack.svg') center right / contain no-repeat;
}
p { margin-top: 7px; color: #5c6e8d; font-size: 15px; line-height: 1.6; max-width: 58%; }
@media (max-width: 1000px) {
  .heading { min-height: 121px; }
  .heading::after { width: 47%; }
  p { font-size: 14px; }
}
@media (min-width: 881px) and (max-height: 870px) {
  .heading { min-height: 108px; padding: 16px 0; }
}
@media (max-width: 600px) {
  .heading { min-height: 106px; padding: 18px 4px; }
  .heading::after { width: 43%; background-size: 285px; background-position: 70% center; inset-inline-end: -6px; mask-image: linear-gradient(90deg, transparent 0%, #000 20%, #000 86%, transparent); }
  p { font-size: 13px; max-width: 62%; margin-top: 5px; }
}
</style>
