<script setup lang="ts">
import { ChartSpline, Puzzle, ScanSearch } from '@lucide/vue'
import { modes } from '../stores/workbench'
import type { Mode } from '../types/governance'

defineProps<{ available?: Mode[], disabled: boolean, backend?: boolean, unified?: boolean }>()
const mode = defineModel<Mode>({ required: true })
const icons = { diagnose: ScanSearch, impute: Puzzle, outlier: ChartSpline }
</script>

<template>
  <fieldset class="field" :disabled="disabled">
    <legend>单项调试</legend>
    <div class="modes">
      <label v-for="option in modes" :key="option.id" class="option" :class="option.id">
        <input v-model="mode" type="radio" name="mode" :value="option.id" :aria-label="backend && option.id === 'diagnose' ? (unified ? '统一智能治理' : '数据诊断') : option.name"
          :disabled="!available?.includes(option.id)">
        <span class="symbol"><component :is="icons[option.id]" :size="23" /></span>
        <span class="mode-copy">
          <strong>{{ backend && option.id === 'diagnose' ? (unified ? '统一智能治理' : '数据诊断') : option.name }}</strong>
          <span>{{ !available || available.includes(option.id) ? option.description : '此案例暂不支持' }}</span>
        </span>
      </label>
    </div>
  </fieldset>
</template>

<style scoped>
.field { padding: 0; border: none; margin: 21px 0 0; min-width: 0; }
legend { padding: 0; font-weight: 600; font-size: 14px; line-height: 22px; color: #253552; }
.modes { margin-top: 9px; }
.modes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.option {
  --tint: #e1ecff; --icon: #2d6dff;
  display: flex; align-items: center; gap: 13px; border: 1px solid #dfe5ef; border-radius: 11px;
  padding: 17px 16px; transition: border-color .15s, background .15s; cursor: pointer;
}
.option.impute { --tint: #e1f8f4; --icon: #0aad98; }
.option.outlier { --tint: #f0eaff; --icon: #8455eb; }
fieldset:disabled .option, fieldset:disabled input { cursor: default; }
fieldset:enabled .option:has(input:disabled) { opacity: .55; cursor: not-allowed; }
fieldset:enabled .option:hover { border-color: #8faefd; }
.option:has(:checked) { background: #f3f7ff; border-color: #437bff; box-shadow: inset 0 0 0 .5px #437bff; }
.option:has(:checked) strong { color: #235ff4; }
.option input {
  order: 1; margin: 0 0 0 auto; appearance: none; width: 17px; height: 17px;
  border: 1.5px solid #cad3e3; border-radius: 50%; flex: none; cursor: pointer; background: white;
}
.option input:checked { border: 5px solid var(--blue); }
.symbol { width: 43px; height: 43px; display: grid; place-items: center; border-radius: 12px; background: var(--tint); color: var(--icon); flex: none; }
.symbol .lucide { stroke-width: 2; }
.mode-copy { display: grid; gap: 5px; }
.mode-copy strong { font-size: 15px; font-weight: 600; line-height: 21px; }
.mode-copy span { font-size: 13px; color: var(--muted); line-height: 19px; }
@media (min-width: 881px) and (max-width: 1160px), (min-width: 761px) and (max-width: 860px) {
  .option { gap: 8px; padding: 14px 10px; }
  .symbol { width: 34px; height: 36px; }
  .mode-copy span { font-size: 12px; }
  .modes { gap: 10px; }
}
@media (min-width: 881px) and (max-width: 930px) {
  .option { gap: 6px; padding-inline: 8px; }
  .symbol { width: 31px; }
}
@media (min-width: 881px) and (max-height: 870px) {
  .field { margin-top: 15px; }
  .modes { margin-top: 7px; }
  .option { padding-block: 12px; }
}
@media (max-width: 760px) {
  .field { margin-top: 16px; }
  .modes { margin-top: 7px; }
  .modes { grid-template-columns: 1fr; gap: 9px; }
  .option { padding: 10px 14px; }
  .mode-copy { gap: 1px; }
  .symbol { width: 38px; height: 38px; }
}
</style>
