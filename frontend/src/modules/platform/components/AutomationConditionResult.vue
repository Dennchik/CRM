<script setup lang="ts">
import {
   AUTOMATION_LINKS,
   type ConditionResult,
} from '@/modules/platform/automationDesigner';
defineProps<{ value: ConditionResult }>();
const linkLabel = (value: string | null) =>
   AUTOMATION_LINKS.find((item) => item.value === value)?.label ??
   'Связанный объект';
</script>
<template>
   <div class="automation-designer__result">
      <p>
         <strong>{{ value.matched ? '✓ Выполнено' : '✕ Не выполнено' }}</strong>
         ·
         <template v-if="value.kind === 'group'">{{
            !value.items.length
               ? 'Без дополнительных условий'
               : value.operator === 'and'
                 ? 'И — все условия'
                 : 'ИЛИ — хотя бы одно'
         }}</template>
         <template v-else-if="value.kind === 'title_contains'"
            >Текст содержит «{{ value.value }}»</template
         >
         <template v-else>Есть связь: {{ linkLabel(value.value) }}</template>
      </p>
      <AutomationConditionResult
         v-for="(item, index) in value.items"
         :key="index"
         :value="item"
      />
   </div>
</template>
