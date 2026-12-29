<script setup lang="ts">
import { computed } from 'vue'
import type { DetectorRun, FillRun, ProfileData, ScoreGroup } from '../types/charts'
import type { Diagnosis } from '../types/diagnosis'
import ProfileCharts from '../components/ProfileCharts.vue'
import RowPlot from '../components/RowPlot.vue'
import ScoreCharts from '../components/ScoreCharts.vue'
import RecordEvidence from '../components/RecordEvidence.vue'

const props = defineProps<{
  profile?: ProfileData
  experiments?: { fills: FillRun[], detectors: DetectorRun[], diagnosis: Diagnosis }
  groups?: ScoreGroup[]
}>()
const task = computed(() => props.groups?.filter(group => !group.benchmark) ?? [])
const benchmark = computed(() => props.groups?.filter(group => group.benchmark) ?? [])
</script>

<template>
  <div class="result-body chart-area">
    <ProfileCharts v-if="profile" :profile="profile" />
    <template v-if="experiments">
      <RowPlot v-if="experiments.fills.length" :runs="experiments.fills">
        <template #default="{ row, run }">
          <RecordEvidence :row="row" :field="run.field" :diagnosis="experiments.diagnosis" />
        </template>
      </RowPlot>
      <RowPlot v-if="experiments.detectors.length" :runs="experiments.detectors">
        <template #default="{ row, run }">
          <RecordEvidence :row="row" :field="run.field" :diagnosis="experiments.diagnosis" />
        </template>
      </RowPlot>
    </template>
    <ScoreCharts v-if="task.length" :groups="task" />
    <ScoreCharts v-if="benchmark.length" :groups="benchmark" benchmark />
  </div>
</template>

<style scoped>
.chart-area { margin-top: 24px; min-width: 0; }
.plot-block + .plot-block { margin-top: 22px; border-top: 1px solid var(--line); padding-top: 22px; }
</style>
