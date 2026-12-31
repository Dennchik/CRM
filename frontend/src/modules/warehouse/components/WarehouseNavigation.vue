<script setup lang="ts">
import {
   computed,
   nextTick,
   onBeforeUnmount,
   onMounted,
   shallowRef,
   useId,
   useTemplateRef,
   watch,
} from 'vue';
import { useRoute } from 'vue-router';
import Collapse from '@/assets/collapse';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import { useAuthStore } from '@/stores/auth';
import {
   documentSection,
   fittingNavigationCount,
   buildWarehouseNavigation,
   type WarehouseNavItem,
} from '../warehouseNavigation';
import '@/scss/components/warehouse-navigation.scss';

const route = useRoute();
const products = useProductAccessStore();
const auth = useAuthStore();
const warehouseNavigation = computed(() =>
   buildWarehouseNavigation(
      products.menuItem,
      ['owner', 'admin'].includes(auth.currentMembership?.role_code ?? '')
   )
);
const root = useTemplateRef<HTMLElement>('root');
const measure = useTemplateRef<HTMLElement>('measure');
const popup = useTemplateRef<HTMLElement>('popup');
const childPopup = useTemplateRef<HTMLElement>('childPopup');
const popupId = useId();
const count = shallowRef(0);
const opened = shallowRef('');
const children = shallowRef<WarehouseNavItem[]>([]);
const childTitle = shallowRef('');
const position = shallowRef({ left: '0px', top: '0px' });
const childPosition = shallowRef({ left: '0px', top: '0px' });
let trigger: HTMLElement | null = null;
let childTrigger: HTMLElement | null = null;
let collapse: Collapse | undefined;
let childCollapse: Collapse | undefined;
let observer: ResizeObserver | undefined;
const visible = computed(() => warehouseNavigation.value.slice(0, count.value));
const more = computed(() => [
   ...warehouseNavigation.value.slice(count.value),
   ...(products.menuItem('warehouse.documents')
      ? [products.menuItem('warehouse.documents')!]
      : []),
]);
const popupItems = shallowRef<WarehouseNavItem[]>([]);
function active(item: WarehouseNavItem): boolean {
   if (item.children) return item.children.some(active);
   if (item.kind)
      return (
         route.path.includes('/warehouse/documents') &&
         documentSection(route.query.kind) === item.kind
      );
   if (typeof item.to === 'string')
      return (
         (route.path === item.to || route.path.startsWith(item.to + '/')) &&
         (item.to !== '/warehouse/documents' || !route.query.kind)
      );
   return (
      typeof item.to === 'object' &&
      'name' in item.to &&
      route.name === item.to.name &&
      (!route.query.kind || item.to.name !== 'warehouse-documents')
   );
}
function close() {
   childCollapse?.hide();
   childTitle.value = '';
   collapse?.hide();
   opened.value = '';
}
function locate(anchor: HTMLElement, nested = false) {
   const rect = anchor.getBoundingClientRect();
   const width = Math.min(256, window.innerWidth - 24);
   const left =
      nested && rect.right + width + 8 < window.innerWidth
         ? rect.right + 4
         : nested && rect.left - width > 12
           ? rect.left - width - 4
           : rect.left;
   return {
      left: `${Math.max(12, Math.min(left, window.innerWidth - width - 12))}px`,
      top: `${Math.max(8, Math.min(nested ? rect.top : rect.bottom + 8, window.innerHeight - 160))}px`,
   };
}
async function toggle(label: string, event: MouseEvent) {
   if (opened.value === label) {
      close();
      return;
   }
   close();
   trigger = event.currentTarget as HTMLElement;
   popupItems.value =
      label === 'Ещё'
         ? more.value
         : (warehouseNavigation.value.find((item) => item.label === label)
              ?.children ?? []);
   opened.value = label;
   position.value = locate(trigger);
   await nextTick();
   collapse?.show();
   popup.value
      ?.querySelector<HTMLElement>('[data-warehouse-nav-action]')
      ?.focus();
}
async function openChildren(item: WarehouseNavItem, event: MouseEvent) {
   if (childTitle.value === item.label) {
      childCollapse?.hide();
      childTitle.value = '';
      return;
   }
   childTrigger = event.currentTarget as HTMLElement;
   children.value = item.children ?? [];
   childTitle.value = item.label;
   childPosition.value = locate(childTrigger, true);
   await nextTick();
   childCollapse?.show();
   childPopup.value
      ?.querySelector<HTMLElement>('[data-warehouse-nav-action]')
      ?.focus();
}
function outside(event: Event) {
   if (
      ![root.value, popup.value, childPopup.value].some((el) =>
         el?.contains(event.target as Node)
      )
   )
      close();
}
function keyboard(event: KeyboardEvent) {
   if (event.key !== 'Escape' || !opened.value) return;
   event.preventDefault();
   if (childTitle.value) {
      childCollapse?.hide();
      childTitle.value = '';
      childTrigger?.focus();
   } else {
      close();
      trigger?.focus();
   }
}
function resize() {
   if (!root.value || !measure.value) return;
   const widths = [...measure.value.children].map(
      (el) => el.getBoundingClientRect().width
   );
   const next = fittingNavigationCount(
      widths.slice(0, -1),
      root.value.clientWidth,
      widths.at(-1) ?? 60,
      4
   );
   if (next !== count.value) {
      close();
      count.value = next;
   }
}
function scrolled(event: Event) {
   if (
      ![popup.value, childPopup.value].some((el) =>
         el?.contains(event.target as Node)
      )
   )
      close();
}
function viewportChanged() {
   close();
   resize();
}
watch(() => route.fullPath, close);
watch(warehouseNavigation, async () => {
   close();
   await nextTick();
   resize();
});
onMounted(() => {
   collapse = new Collapse(popup.value!);
   childCollapse = new Collapse(childPopup.value!);
   observer = new ResizeObserver(resize);
   observer.observe(root.value!);
   observer.observe(measure.value!);
   resize();
   void document.fonts.ready.then(resize);
   document.addEventListener('pointerdown', outside);
   document.addEventListener('keydown', keyboard);
   document.addEventListener('focusin', outside);
   window.addEventListener('resize', viewportChanged);
   window.addEventListener('scroll', scrolled, true);
});
onBeforeUnmount(() => {
   observer?.disconnect();
   collapse?.destroy();
   childCollapse?.destroy();
   document.removeEventListener('pointerdown', outside);
   document.removeEventListener('keydown', keyboard);
   document.removeEventListener('focusin', outside);
   window.removeEventListener('resize', viewportChanged);
   window.removeEventListener('scroll', scrolled, true);
});
</script>

<template>
   <div ref="root" class="warehouse-nav" data-warehouse-nav>
      <div
         ref="measure"
         class="warehouse-nav__measure"
         aria-hidden="true"
         inert
      >
         <span
            v-for="item in warehouseNavigation"
            :key="item.label"
            class="warehouse-nav__item"
            >{{ item.label
            }}<span v-if="item.children" class="warehouse-nav__chevron"
               >⌄</span
            ></span
         >
         <span class="warehouse-nav__item"
            >Ещё<span class="warehouse-nav__chevron">⌄</span></span
         >
      </div>
      <template v-for="item in visible" :key="item.label">
         <RouterLink
            v-if="item.to"
            :to="item.to"
            :aria-current="active(item) ? 'page' : undefined"
            class="warehouse-nav__item"
            :class="{ 'warehouse-nav__item--active': active(item) }"
            >{{ item.label }}</RouterLink
         >
         <button
            v-else
            type="button"
            class="button warehouse-nav__item"
            :class="{
               'warehouse-nav__item--active':
                  opened === item.label || active(item),
            }"
            :aria-expanded="opened === item.label"
            :aria-controls="popupId"
            @click="toggle(item.label, $event)"
         >
            <span>{{ item.label }}</span><span
               class="warehouse-nav__chevron"
               aria-hidden="true"
               >⌄</span
            >
         </button>
      </template>
      <button
         type="button"
         class="button warehouse-nav__item"
         :class="{
            'warehouse-nav__item--active':
               opened === 'Ещё' || more.some(active),
         }"
         :aria-expanded="opened === 'Ещё'"
         :aria-controls="popupId"
         @click="toggle('Ещё', $event)"
      >
         <span>Ещё</span
         ><span class="warehouse-nav__chevron" aria-hidden="true">⌄</span>
      </button>
      <Teleport to="body">
         <div
            :id="popupId"
            ref="popup"
            class="warehouse-nav__popup"
            :style="position"
            data-warehouse-popup
            hidden
            inert
         >
            <nav
               class="warehouse-nav__links"
               :aria-label="opened || 'Дополнительные разделы склада'"
            >
               <template v-for="item in popupItems" :key="item.label">
                  <RouterLink
                     v-if="item.to"
                     :to="item.to"
                     data-warehouse-nav-action
                     class="warehouse-nav__link"
                     :class="{ 'warehouse-nav__link--active': active(item) }"
                     >{{ item.label }}</RouterLink
                  >
                  <button
                     v-else
                     type="button"
                     data-warehouse-nav-action
                     class="button warehouse-nav__link"
                     :aria-expanded="childTitle === item.label"
                     :aria-controls="`${popupId}-child`"
                     @click="openChildren(item, $event)"
                  >
                     <span>{{ item.label }}</span><span aria-hidden="true"
                        >›</span
                     >
                  </button>
               </template>
            </nav>
         </div>
         <div
            :id="`${popupId}-child`"
            ref="childPopup"
            class="warehouse-nav__popup warehouse-nav__popup--child"
            :style="childPosition"
            data-warehouse-popup
            hidden
            inert
         >
            <nav
               class="warehouse-nav__links"
               :aria-label="childTitle || 'Подразделы'"
            >
               <RouterLink
                  v-for="item in children"
                  :key="item.label"
                  :to="item.to!"
                  data-warehouse-nav-action
                  class="warehouse-nav__link"
                  >{{ item.label }}</RouterLink
               >
            </nav>
         </div>
      </Teleport>
   </div>
</template>
