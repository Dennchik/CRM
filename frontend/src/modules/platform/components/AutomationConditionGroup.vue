<script setup lang="ts">
import CustomSelect from '@/core/CustomSelect.vue';
import { AUTOMATION_LINKS } from '@/modules/platform/automationDesigner';
import type {
   AutomationCondition,
   ConditionGroup,
} from '@/modules/platform/automationConditions';

const props = withDefaults(
   defineProps<{
      modelValue: ConditionGroup;
      depth: number;
      disabled: boolean;
      remainingLeaves: number;
      remainingNodes: number;
      linkOptions?: typeof AUTOMATION_LINKS;
      textLabel?: string;
   }>(),
   { linkOptions: () => AUTOMATION_LINKS, textLabel: 'Фрагмент названия' }
);
const emit = defineEmits<{
   'update:modelValue': [value: ConditionGroup];
   remove: [];
}>();
const operators = [
   { value: 'and', label: 'И — все условия' },
   { value: 'or', label: 'ИЛИ — хотя бы одно' },
];
const kinds = [
   { value: 'title_contains', label: 'Текст содержит' },
   { value: 'has_link', label: 'Есть связь с объектом' },
];
function replace(index: number, value: AutomationCondition) {
   emit('update:modelValue', {
      ...props.modelValue,
      items: props.modelValue.items.map((item, i) =>
         i === index ? value : item
      ),
   });
}
function remove(index: number) {
   const items = props.modelValue.items.filter((_, i) => i !== index);
   if (!items.length) emit('remove');
   else emit('update:modelValue', { ...props.modelValue, items });
}
function add(group = false) {
   const leaf: AutomationCondition = { kind: 'title_contains', value: '' };
   emit('update:modelValue', {
      ...props.modelValue,
      items: [
         ...props.modelValue.items,
         group ? { kind: 'group', operator: 'and', items: [leaf] } : leaf,
      ],
   });
}
function changeKind(index: number, value: string) {
   replace(
      index,
      value === 'has_link'
         ? { kind: 'has_link', value: 'company' }
         : { kind: 'title_contains', value: '' }
   );
}
</script>
<template>
   <fieldset class="automation-designer__group" :disabled="disabled">
      <legend>Группа {{ depth }}</legend>
      <div class="automation-designer__actions">
         <CustomSelect
            :model-value="modelValue.operator"
            :options="operators"
            :disabled="disabled"
            accessible-label="Объединение условий группы"
            @update:model-value="
               emit('update:modelValue', {
                  ...modelValue,
                  operator: $event === 'or' ? 'or' : 'and',
               })
            "
         />
         <button
            type="button"
            class="button"
            :disabled="disabled"
            @click="emit('remove')"
         >
            <span>Удалить группу</span>
         </button>
      </div>
      <template v-for="(item, index) in modelValue.items" :key="index">
         <AutomationConditionGroup
            v-if="item.kind === 'group'"
            :model-value="item"
            :depth="depth + 1"
            :disabled="disabled"
            :link-options="linkOptions"
            :text-label="textLabel"
            :remaining-leaves="remainingLeaves"
            :remaining-nodes="remainingNodes"
            @update:model-value="replace(index, $event)"
            @remove="remove(index)"
         />
         <div v-else class="automation-designer__condition">
            <CustomSelect
               :model-value="item.kind"
               :options="kinds"
               :disabled="disabled"
               accessible-label="Вид условия"
               @update:model-value="changeKind(index, String($event))"
            />
            <label
               v-if="item.kind === 'title_contains'"
               class="automation-designer__field"
               >{{ textLabel
               }}<input
                  :value="item.value"
                  maxlength="100"
                  :disabled="disabled"
                  @input="
                     replace(index, {
                        kind: 'title_contains',
                        value: ($event.target as HTMLInputElement).value,
                     })
                  "
            /></label>
            <CustomSelect
               v-else
               :model-value="item.value"
               :options="linkOptions"
               :disabled="disabled"
               accessible-label="Вид связанного объекта"
               @update:model-value="
                  replace(index, {
                     kind: 'has_link',
                     value:
                        linkOptions.find((link) => link.value === $event)
                           ?.value ?? 'company',
                  })
               "
            />
            <button
               type="button"
               class="button"
               :disabled="disabled"
               @click="remove(index)"
            >
               <span>Удалить условие</span>
            </button>
         </div>
      </template>
      <div class="automation-designer__actions">
         <button
            type="button"
            class="button"
            :disabled="
               disabled ||
               remainingLeaves < 1 ||
               remainingNodes < 1 ||
               modelValue.items.length >= 12
            "
            @click="add()"
         >
            <span>Добавить условие</span>
         </button>
         <button
            type="button"
            class="button"
            :disabled="
               disabled ||
               depth >= 3 ||
               remainingLeaves < 1 ||
               remainingNodes < 2 ||
               modelValue.items.length >= 12
            "
            @click="add(true)"
         >
            <span>Добавить группу</span>
         </button>
      </div>
   </fieldset>
</template>
