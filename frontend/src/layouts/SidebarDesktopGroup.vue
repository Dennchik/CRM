<script setup lang="ts">
import {
   computed,
   onMounted,
   onScopeDispose,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import { useRoute } from 'vue-router';
import Collapse from '@/assets/collapse';
import { useProductAccessStore } from '@/modules/platform/productAccess';

const props = defineProps<{ collapsed: boolean }>();
const route = useRoute();
const access = useProductAccessStore();
const panel = useTemplateRef<HTMLElement>('panel');
const panelId = useId();
const expanded = shallowRef(true);
let collapse: Collapse | undefined;
const items = computed(() => [
   { key: 'all', label: 'Чаты', icon: 'icon icon-comments', available: true },
   ...(access.hasCapability('messenger', 'messenger.channels')
      ? [
           {
              key: 'channels',
              label: 'Каналы',
              icon: 'pi pi-megaphone',
              available: true,
           },
        ]
      : []),
   { key: 'feed', label: 'Лента', icon: 'pi pi-list', available: false },
   {
      key: 'calendar',
      label: 'Календарь',
      icon: 'icon icon-calendar-date',
      available: false,
   },
   {
      key: 'documents',
      label: 'Документы',
      icon: 'icon icon-clipboard-list',
      available: false,
   },
   { key: 'boards', label: 'Доски', icon: 'pi pi-th-large', available: false },
   { key: 'disk', label: 'Диск', icon: 'pi pi-folder', available: false },
   {
      key: 'mail',
      label: 'Почта',
      icon: 'icon icon-mail-open',
      available: false,
   },
   ...(access.canOpen('tasks', 'task.view') &&
   access.hasCapability('tasks', 'tasks.projects')
      ? [
           {
              key: 'projects',
              label: 'Проекты',
              icon: 'icon icon-folders',
              available: true,
           },
        ]
      : []),
]);
function selected(key: string) {
   return (
      route.name === 'dashboard' &&
      (key === 'projects' || key === 'channels'
         ? route.query.tool === key
         : route.query.tool !== 'projects' && route.query.tool !== 'channels')
   );
}
function toggle() {
   expanded.value = !expanded.value;
   if (expanded.value) collapse?.show();
   else collapse?.hide();
}
watch(
   () => route.fullPath,
   () => {
      if (route.name === 'dashboard' && !expanded.value) {
         expanded.value = true;
         collapse?.show();
      }
   }
);
onMounted(() => {
   collapse = new Collapse(panel.value!, { duration: 180 });
});
onScopeDispose(() => collapse?.destroy());
</script>

<template>
   <section
      class="sidebar-desktop"
      :class="{ 'sidebar-desktop--collapsed': props.collapsed }"
      aria-label="Рабочий стол"
   >
      <button
         class="button sidebar__nav-item sidebar-desktop__trigger"
         type="button"
         :aria-expanded="expanded"
         :aria-controls="panelId"
         :title="props.collapsed ? 'Рабочий стол' : undefined"
         @click="toggle"
      >
         <i class="icon icon-work-desk" aria-hidden="true" />
         <span :class="{ 'is-hidden': props.collapsed }">Рабочий стол</span>
         <i
            class="icon icon-down-arrow sidebar-desktop__chevron"
            :class="{ 'is-expanded': expanded }"
            aria-hidden="true"
         />
      </button>
      <div :id="panelId" ref="panel" class="sidebar-desktop__panel _show">
         <div class="sidebar-desktop__items">
            <template v-for="item in items" :key="item.key">
               <RouterLink
                  v-if="item.available"
                  class="sidebar__nav-item"
                  :class="{ 'sidebar__nav-item--active': selected(item.key) }"
                  :to="{ name: 'dashboard', query: { tool: item.key } }"
                  :aria-current="selected(item.key) ? 'page' : undefined"
                  :aria-label="item.label"
                  :title="props.collapsed ? item.label : undefined"
               >
                  <i :class="item.icon" aria-hidden="true" /><span
                     :class="{ 'is-hidden': props.collapsed }"
                     >{{ item.label }}</span
                  >
               </RouterLink>
               <button
                  v-else
                  class="button sidebar__nav-item"
                  type="button"
                  disabled
                  :aria-label="`${item.label} — пока недоступно`"
                  :title="`${item.label} — пока недоступно`"
               >
                  <i :class="item.icon" aria-hidden="true" /><span
                     :class="{ 'is-hidden': props.collapsed }"
                     >{{ item.label }}</span
                  >
               </button>
            </template>
         </div>
      </div>
   </section>
</template>
