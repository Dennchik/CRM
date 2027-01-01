<script setup lang="ts">
import {
   computed,
   nextTick,
   onMounted,
   onScopeDispose,
   ref,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import Collapse from '@/assets/collapse';
import { useWorkspacePreferences } from '../useWorkspacePreferences';
import { cloneWorkspace, type HeaderNavigationKey } from '../workspace';
import {
   fittingWorkspaceNavigation,
   headerNavigation,
} from '../headerNavigation';
import '@/scss/components/workspace-navigation.scss';

const preferences = useWorkspacePreferences();
const root = useTemplateRef<HTMLElement>('root');
const measure = useTemplateRef<HTMLElement>('measure');
const popup = useTemplateRef<HTMLElement>('popup');
const dialog = useTemplateRef<HTMLDialogElement>('dialog');
const popupId = useId();
const titleId = useId();
const count = ref(0);
const open = ref(false);
const configuring = ref(false);
const selected = ref<HeaderNavigationKey[]>([]);
const position = shallowRef({ left: '0px', top: '0px' });
let collapse: Collapse | undefined;
let observer: ResizeObserver | undefined;
let trigger: HTMLElement | null = null;
const hidden = computed(
   () => preferences.preference.value.layout.header_hidden ?? ['boards', 'feed']
);
const configured = computed(() =>
   headerNavigation.filter((item) => !hidden.value.includes(item.key))
);
const visible = computed(() => configured.value.slice(0, count.value));
const overflow = computed(() => configured.value.slice(count.value));
const manuallyHidden = computed(() =>
   headerNavigation.filter((item) => hidden.value.includes(item.key))
);
function close() {
   open.value = false;
   collapse?.hide();
}
async function toggle(event: MouseEvent) {
   if (open.value) {
      close();
      return;
   }
   trigger = event.currentTarget as HTMLElement;
   const rect = trigger.getBoundingClientRect();
   position.value = {
      left: `${Math.max(12, Math.min(rect.left, window.innerWidth - 272))}px`,
      top: `${rect.bottom + 8}px`,
   };
   open.value = true;
   await nextTick();
   collapse?.show();
   popup.value
      ?.querySelector<HTMLButtonElement>(
         '[data-workspace-navigation-action]:not(:disabled)'
      )
      ?.focus();
}
function resize() {
   if (!root.value || !measure.value) return;
   const widths = [...measure.value.children].map(
      (el) => el.getBoundingClientRect().width
   );
   const next = fittingWorkspaceNavigation(
      widths.slice(0, -1),
      root.value.clientWidth,
      widths.at(-1) ?? 64
   );
   if (next !== count.value) {
      close();
      count.value = next;
   }
}
function outside(event: Event) {
   if (
      ![root.value, popup.value].some((el) =>
         el?.contains(event.target as Node)
      )
   )
      close();
}
function keyboard(event: KeyboardEvent) {
   if (event.key === 'Escape' && open.value) {
      event.preventDefault();
      close();
      trigger?.focus();
   }
}
function startSettings() {
   selected.value = headerNavigation
      .filter((item) => !hidden.value.includes(item.key))
      .map((item) => item.key);
   close();
   configuring.value = true;
   dialog.value?.showModal();
}
function closeSettings() {
   if (preferences.saving.value) return;
   configuring.value = false;
   dialog.value?.close();
   trigger?.focus({ preventScroll: true });
}
async function apply() {
   const layout = cloneWorkspace(preferences.preference.value.layout);
   layout.header_hidden = headerNavigation
      .filter((item) => !selected.value.includes(item.key))
      .map((item) => item.key);
   if (await preferences.save(layout)) closeSettings();
}
async function reset() {
   const layout = cloneWorkspace(preferences.preference.value.layout);
   layout.header_hidden = ['boards', 'feed'];
   if (await preferences.save(layout)) close();
}
watch(configured, async () => {
   await nextTick();
   resize();
});
watch(
   preferences.identity,
   () => {
      close();
      configuring.value = false;
      dialog.value?.close();
   },
   { flush: 'sync' }
);
onMounted(() => {
   collapse = new Collapse(popup.value!);
   observer = new ResizeObserver(resize);
   observer.observe(root.value!);
   observer.observe(measure.value!);
   resize();
   void document.fonts.ready.then(resize);
   document.addEventListener('pointerdown', outside);
   document.addEventListener('keydown', keyboard);
   window.addEventListener('resize', close);
});
onScopeDispose(() => {
   collapse?.destroy();
   observer?.disconnect();
   document.removeEventListener('pointerdown', outside);
   document.removeEventListener('keydown', keyboard);
   window.removeEventListener('resize', close);
});
</script>
<template>
   <div ref="root" class="workspace-navigation">
      <template v-for="item in visible" :key="item.key">
         <RouterLink
            v-if="item.available"
            :to="{ name: 'dashboard', query: { tool: 'all' } }"
            class="header__section-link header__section-link--active workspace-navigation__item"
            ><span>{{ item.label }}</span></RouterLink
         >
         <button
            v-else
            class="button header__section-link workspace-navigation__item"
            type="button"
            disabled
            :title="`${item.label} — пока недоступно`"
         >
            <span>{{ item.label }}</span><span
               v-if="item.dropdown"
               class="workspace-navigation__chevron"
               aria-hidden="true"
               >⌄</span
            >
         </button>
      </template>
      <button
         class="button header__section-link workspace-navigation__item workspace-navigation__more"
         type="button"
         :aria-expanded="open"
         :aria-controls="popupId"
         @click="toggle"
      >
         <span>Ещё</span
         ><span class="workspace-navigation__chevron" aria-hidden="true"
            >⌄</span
         >
      </button>
      <div
         ref="measure"
         class="workspace-navigation__measure"
         aria-hidden="true"
         inert
      >
         <span
            v-for="item in configured"
            :key="item.key"
            class="header__section-link workspace-navigation__item"
            >{{ item.label
            }}<span v-if="item.dropdown" class="workspace-navigation__chevron"
               >⌄</span
            ></span
         >
         <span
            class="header__section-link workspace-navigation__item workspace-navigation__more"
            >Ещё<span class="workspace-navigation__chevron">⌄</span></span
         >
      </div>
      <Teleport to="body">
         <div
            :id="popupId"
            ref="popup"
            class="workspace-navigation-popup"
            :style="position"
            hidden
            aria-label="Дополнительные разделы"
         >
            <template v-for="item in overflow" :key="item.key">
               <RouterLink
                  v-if="item.available"
                  :to="{ name: 'dashboard', query: { tool: 'all' } }"
                  data-workspace-navigation-action
                  class="button workspace-navigation-popup__action"
                  @click="close"
                  >{{ item.label }}</RouterLink
               >
               <button
                  v-else
                  data-workspace-navigation-action
                  class="button workspace-navigation-popup__action"
                  type="button"
                  disabled
                  :title="`${item.label} — пока недоступно`"
               >
                  <span>{{ item.label }}</span>
               </button>
            </template>
            <div class="workspace-navigation-popup__heading">Управление</div>
            <button
               data-workspace-navigation-action
               class="button workspace-navigation-popup__action"
               type="button"
               :disabled="!preferences.ready.value"
               @click="startSettings"
            >
               <span aria-hidden="true">⚙</span><span>Настроить меню</span>
            </button>
            <button
               data-workspace-navigation-action
               class="button workspace-navigation-popup__action"
               type="button"
               :disabled="
                  preferences.saving.value ||
                  !preferences.ready.value ||
                  preferences.conflict.value
               "
               @click="reset"
            >
               <span>Вернуть меню по умолчанию</span>
            </button>
            <div
               v-if="manuallyHidden.length"
               class="workspace-navigation-popup__heading"
            >
               Скрытые
            </div>
            <template v-for="item in manuallyHidden" :key="item.key">
               <RouterLink
                  v-if="item.available"
                  :to="{ name: 'dashboard', query: { tool: 'all' } }"
                  data-workspace-navigation-action
                  class="button workspace-navigation-popup__action"
                  @click="close"
                  >{{ item.label }}</RouterLink
               >
               <button
                  v-else
                  data-workspace-navigation-action
                  class="button workspace-navigation-popup__action"
                  type="button"
                  disabled
                  :title="`${item.label} — пока недоступно`"
               >
                  <span>{{ item.label }}</span>
               </button>
            </template>
            <p
               v-if="preferences.error.value"
               class="workspace-navigation-popup__error"
               role="alert"
            >
               {{ preferences.error.value }}
            </p>
         </div>
      </Teleport>
      <dialog
         ref="dialog"
         class="workspace-navigation-settings"
         :aria-labelledby="titleId"
         @cancel.prevent="closeSettings"
      >
         <header class="workspace-navigation-settings__header">
            <h2 :id="titleId">Настройка меню</h2>
            <button
               class="button"
               type="button"
               aria-label="Закрыть"
               :disabled="preferences.saving.value"
               @click="closeSettings"
            >
               <span>×</span>
            </button>
         </header>
         <p>
            Выберите пункты верхнего меню. Настройка сохраняется для вас в
            текущей организации.
         </p>
         <form @submit.prevent="apply">
            <div class="workspace-navigation-settings__items">
               <label v-for="item in headerNavigation" :key="item.key"
                  ><input
                     v-model="selected"
                     type="checkbox"
                     :value="item.key"
                     :disabled="preferences.saving.value"
                  />{{ item.label }}</label
               >
            </div>
            <p v-if="preferences.error.value" role="alert">
               {{ preferences.error.value }}
            </p>
            <button
               v-if="preferences.conflict.value"
               class="button button--secondary"
               type="button"
               @click="preferences.load"
            >
               <span>Загрузить сохранённое</span>
            </button>
            <div class="workspace-navigation-settings__actions">
               <button
                  class="button button--secondary"
                  type="button"
                  :disabled="preferences.saving.value"
                  @click="closeSettings"
               >
                  <span>Отмена</span></button
               ><button
                  class="button button--primary"
                  type="submit"
                  :disabled="
                     preferences.saving.value || preferences.conflict.value
                  "
               >
                  <span>{{
                     preferences.saving.value ? 'Сохранение…' : 'Применить'
                  }}</span>
               </button>
            </div>
         </form>
      </dialog>
   </div>
</template>
