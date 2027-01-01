<script setup lang="ts" generic="T extends string | number | null | undefined">
import {
   computed,
   nextTick,
   onBeforeUnmount,
   onMounted,
   ref,
   useId,
   watch,
} from 'vue';
import { CustomSelect as SelectController } from '@/assets/select';
import '../scss/components/select.scss';

defineOptions({ inheritAttrs: false });
const props = withDefaults(
   defineProps<{
      modelValue: T;
      options: readonly object[];
      optionLabel?: string;
      optionValue?: string;
      selectionStyle?: 'fill' | 'check';
      accessibleLabel: string;
      placeholder?: string;
      showClear?: boolean;
      disabled?: boolean;
      required?: boolean;
      fluid?: boolean;
      filter?: boolean;
      remoteFilter?: boolean;
      loading?: boolean;
      filterPlaceholder?: string;
      emptyMessage?: string;
      emptyFilterMessage?: string;
      appendTo?: string | HTMLElement;
   }>(),
   {
      optionLabel: 'label',
      optionValue: 'value',
      placeholder: 'Выберите значение',
      filterPlaceholder: 'Поиск…',
      emptyMessage: 'Нет доступных вариантов',
      emptyFilterMessage: 'Ничего не найдено',
   }
);
const emit = defineEmits<{
   'update:modelValue': [value: T];
   show: [];
   hide: [];
   filter: [event: { value: string }];
}>();

const id = useId();
const listId = `${id}-list`;
const open = ref(false);
const query = ref('');
const activeIndex = ref(-1);
let controller: SelectController | undefined;

const normalized = computed(() =>
   props.options.map((option) => ({
      value: Reflect.get(option, props.optionValue) as T,
      label: String(Reflect.get(option, props.optionLabel) ?? ''),
      disabled: Reflect.get(option, 'disabled') === true,
   }))
);
const selected = computed(() =>
   normalized.value.find((option) => Object.is(option.value, props.modelValue))
);
const visibleOptions = computed(() => {
   if (props.remoteFilter || !query.value.trim()) return normalized.value;
   const parts = query.value.toLocaleLowerCase().trim().split(/\s+/);
   return normalized.value.filter((option) =>
      parts.every((part) => option.label.toLocaleLowerCase().includes(part))
   );
});
const activeId = computed(() =>
   open.value && activeIndex.value >= 0
      ? `${id}-option-${activeIndex.value}`
      : undefined
);

function getElement<E extends HTMLElement>(attribute: string) {
   return document.querySelector<E>(`[data-${attribute}="${CSS.escape(id)}"]`);
}

function focusButton() {
   getElement<HTMLButtonElement>('select-trigger')?.focus({
      preventScroll: true,
   });
}

function setActive(index: number) {
   activeIndex.value = index;
   if (index >= 0)
      void nextTick(() => {
         document
            .querySelector<HTMLElement>(
               `[data-select-option="${CSS.escape(id)}-${index}"]`
            )
            ?.scrollIntoView({ block: 'nearest' });
      });
}

function resetActive() {
   const index = visibleOptions.value.findIndex(
      (option) => Object.is(option.value, props.modelValue) && !option.disabled
   );
   activeIndex.value =
      index >= 0
         ? index
         : visibleOptions.value.findIndex((option) => !option.disabled);
}

function onOpenChange(value: boolean) {
   open.value = value;
   if (value) {
      resetActive();
      emit('show');
      if (props.filter)
         void nextTick(() =>
            getElement<HTMLInputElement>('select-search')?.focus({
               preventScroll: true,
            })
         );
   } else {
      query.value = '';
      activeIndex.value = -1;
      emit('hide');
   }
}

function choose(index: number) {
   const option = visibleOptions.value[index];
   if (!option || option.disabled || props.disabled) return;
   emit('update:modelValue', option.value);
   controller?.hide();
   focusButton();
}

function clear() {
   if (props.disabled) return;
   emit('update:modelValue', null as T);
   controller?.hide();
   focusButton();
}

function updateQuery(event: Event) {
   query.value = (event.target as HTMLInputElement).value;
   if (props.remoteFilter) emit('filter', { value: query.value });
   activeIndex.value = -1;
}

function handleKey(event: KeyboardEvent) {
   if (props.disabled) return;
   if (event.key === 'Escape' && open.value) {
      event.preventDefault();
      event.stopPropagation();
      controller?.hide();
      focusButton();
      return;
   }
   if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open.value) {
         controller?.show();
         return;
      }
      const length = visibleOptions.value.length;
      const direction = event.key === 'ArrowDown' ? 1 : -1;
      let index = activeIndex.value;
      if (index < 0 && direction < 0) index = 0;
      for (let count = 0; count < length; count++) {
         index = (index + direction + length) % length;
         if (!visibleOptions.value[index]?.disabled) {
            setActive(index);
            break;
         }
      }
   } else if (event.key === 'Enter' && open.value && activeIndex.value >= 0) {
      event.preventDefault();
      choose(activeIndex.value);
   }
}

watch(visibleOptions, () => {
   if (open.value) resetActive();
});
watch(
   () => props.disabled,
   (disabled) => {
      if (disabled) controller?.hide();
   }
);

onMounted(() => {
   const root = getElement<HTMLElement>('select-root');
   const button = getElement<HTMLButtonElement>('select-trigger');
   const dropdown = getElement<HTMLElement>('select-panel');
   if (root && button && dropdown)
      controller = new SelectController(root, button, dropdown, {
         onOpenChange,
      });
});
onBeforeUnmount(() => controller?.destroy());
</script>

<template>
   <div
      :data-select-root="id"
      class="select"
      :class="{ 'select--fluid': fluid, 'select--disabled': disabled }"
      v-bind="$attrs"
   >
      <div class="select__control">
         <button
            :data-select-trigger="id"
            class="button select__button"
            type="button"
            role="combobox"
            :disabled="disabled"
            :aria-label="accessibleLabel"
            :aria-expanded="open"
            :aria-required="required"
            :aria-controls="listId"
            :aria-activedescendant="activeId"
            aria-haspopup="listbox"
            @click="controller?.toggle()"
            @keydown="handleKey"
         >
            <span
               class="select__button-text"
               :class="{ 'select__button-text--placeholder': !selected }"
            >
               {{ selected?.label ?? placeholder }}
            </span>
            <i
               :class="['pi', open ? 'pi-chevron-up' : 'pi-chevron-down']"
               aria-hidden="true"
            ></i>
         </button>
         <button
            v-if="showClear && modelValue != null"
            class="button select__clear"
            type="button"
            :disabled="disabled"
            :aria-label="`Очистить: ${accessibleLabel}`"
            @click="clear"
         >
            <i class="icon icon-close" aria-hidden="true"></i>
         </button>
      </div>
      <Teleport :to="appendTo ?? 'body'">
         <div
            :data-select-panel="id"
            class="select__dropdown _collapse"
            :class="{ 'select__dropdown--check': selectionStyle === 'check' }"
            hidden
         >
            <div v-if="filter" class="select__search-wrap">
               <input
                  :data-select-search="id"
                  class="select__search"
                  type="search"
                  role="combobox"
                  :value="query"
                  :placeholder="filterPlaceholder"
                  :aria-label="`Поиск: ${accessibleLabel}`"
                  aria-expanded="true"
                  :aria-controls="listId"
                  :aria-activedescendant="activeId"
                  @input="updateQuery"
                  @keydown="handleKey"
               />
            </div>
            <div
               :id="listId"
               class="select__list"
               role="listbox"
               :aria-label="accessibleLabel"
               :aria-busy="loading"
            >
               <button
                  v-for="(option, index) in visibleOptions"
                  :id="`${id}-option-${index}`"
                  :key="index"
                  :data-select-option="`${id}-${index}`"
                  class="button select__item"
                  :class="{
                     _selected: Object.is(option.value, modelValue),
                     'select__item--active': activeIndex === index,
                  }"
                  type="button"
                  role="option"
                  tabindex="-1"
                  :aria-selected="Object.is(option.value, modelValue)"
                  :disabled="option.disabled"
                  @mousedown.prevent
                  @click="choose(index)"
               >
                  <span
                     v-if="selectionStyle === 'check'"
                     class="select__check"
                     aria-hidden="true"
                     >{{
                        Object.is(option.value, modelValue) ? '✓' : ''
                     }}</span><span>{{ option.label }}</span>
               </button>
            </div>
            <p v-if="loading" class="select__empty" role="status">Загрузка…</p>
            <p v-else-if="!visibleOptions.length" class="select__empty">
               {{ query ? emptyFilterMessage : emptyMessage }}
            </p>
            <div
               v-if="$slots.footer"
               class="select__footer"
               @keydown.esc.stop.prevent="
                  controller?.hide();
                  focusButton();
               "
            >
               <slot name="footer" />
            </div>
         </div>
      </Teleport>
   </div>
</template>
