<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import { useWarehouseAccessStore } from '@/modules/warehouse/access';
import '@/scss/components/sidebar.scss';

const collapsed = defineModel<boolean>('collapsed', { default: false });
const route = useRoute();
const authStore = useAuthStore();
const warehouseAccess = useWarehouseAccessStore();
const canManageProducts = computed(() => {
   const role = authStore.currentMembership?.role_code;
   return role === 'owner' || role === 'admin';
});

const MENU_GAP_PX = 6;
const VIEWPORT_PADDING_PX = 8;
const SUBMENU_CLOSE_DELAY_MS = 180;

const settingsOpen = ref(false);
const submenuOpen = ref(false);
const settingsMenuStyle = ref<Record<string, string>>({});
const submenuMenuStyle = ref<Record<string, string>>({});
let submenuCloseTimer: ReturnType<typeof setTimeout> | undefined;

function isCurrentSection(path: string) {
   return path === '/'
      ? route.path === '/'
      : route.path === path || route.path.startsWith(`${path}/`);
}

function getSettingsTrigger() {
   return document.querySelector<HTMLButtonElement>(
      '[data-sidebar-settings-trigger]'
   );
}

function updateSubmenuPosition() {
   const panel = document.querySelector<HTMLElement>(
      '[data-sidebar-settings-panel]'
   );
   const anchor = document.querySelector<HTMLElement>(
      '[data-settings-submenu-trigger]'
   );
   if (!panel || !anchor) return;

   const submenu = document.querySelector<HTMLElement>(
      '[data-sidebar-settings-submenu]'
   );
   const panelRect = panel.getBoundingClientRect();
   const anchorRect = anchor.getBoundingClientRect();
   const submenuWidth = submenu?.offsetWidth ?? 280;
   const submenuHeight = submenu?.offsetHeight ?? 230;

   const left = Math.max(
      VIEWPORT_PADDING_PX,
      Math.min(
         panelRect.right + MENU_GAP_PX,
         window.innerWidth - submenuWidth - VIEWPORT_PADDING_PX
      )
   );
   const top = Math.max(
      VIEWPORT_PADDING_PX,
      Math.min(
         anchorRect.top,
         window.innerHeight - submenuHeight - VIEWPORT_PADDING_PX
      )
   );
   submenuMenuStyle.value = { left: `${left}px`, top: `${top}px` };
}

function updateSettingsPosition() {
   const trigger = getSettingsTrigger();
   if (!trigger) return;

   const rect = trigger.getBoundingClientRect();
   const bottom = Math.min(
      window.innerHeight - VIEWPORT_PADDING_PX,
      Math.max(VIEWPORT_PADDING_PX, window.innerHeight - rect.top + MENU_GAP_PX)
   );
   const left = Math.max(VIEWPORT_PADDING_PX, rect.left);
   settingsMenuStyle.value = { left: `${left}px`, bottom: `${bottom}px` };

   if (submenuOpen.value) updateSubmenuPosition();
}

function cancelSubmenuClose() {
   if (submenuCloseTimer === undefined) return;
   clearTimeout(submenuCloseTimer);
   submenuCloseTimer = undefined;
}

function closeSubmenuNow() {
   cancelSubmenuClose();
   submenuOpen.value = false;
}

function openSubmenu() {
   if (!settingsOpen.value) return;
   cancelSubmenuClose();
   if (submenuOpen.value) {
      updateSubmenuPosition();
      return;
   }
   submenuOpen.value = true;
   void nextTick(updateSubmenuPosition);
}

function scheduleSubmenuClose() {
   cancelSubmenuClose();
   submenuCloseTimer = setTimeout(() => {
      submenuCloseTimer = undefined;
      submenuOpen.value = false;
   }, SUBMENU_CLOSE_DELAY_MS);
}

function focusSubmenuTrigger() {
   document
      .querySelector<HTMLButtonElement>('[data-settings-submenu-trigger]')
      ?.focus({ preventScroll: true });
}

function onSubmenuKeydownRight() {
   if (!submenuOpen.value) {
      openSubmenu();
      return;
   }
   void nextTick(() => {
      document
         .querySelector<HTMLButtonElement>('[data-settings-submenu-action]')
         ?.focus({ preventScroll: true });
   });
}

function closeSettings(restoreFocus = false) {
   settingsOpen.value = false;
   closeSubmenuNow();
   if (restoreFocus) {
      void nextTick(() => getSettingsTrigger()?.focus({ preventScroll: true }));
   }
}

function openSettings() {
   if (settingsOpen.value) return;
   updateSettingsPosition();
   settingsOpen.value = true;
   void nextTick(() => {
      updateSettingsPosition();
      document
         .querySelector<HTMLElement>('[data-settings-autofocus]')
         ?.focus({ preventScroll: true });
   });
}

function prepareSettingsEnter(element: Element) {
   element.removeAttribute('inert');
}

function prepareSettingsLeave(element: Element) {
   element.setAttribute('inert', '');
}

function toggleSettings() {
   if (settingsOpen.value) {
      closeSettings();
      return;
   }
   openSettings();
}

function toggleSidebarCollapsed() {
   collapsed.value = !collapsed.value;
   closeSettings();
}

function onOutsidePointer(event: PointerEvent) {
   if (!settingsOpen.value) return;
   const target = event.target;
   if (target instanceof Element && target.closest('[data-sidebar-settings]')) {
      return;
   }
   closeSettings();
}

function onDocumentKeydown(event: KeyboardEvent) {
   if (!settingsOpen.value || event.key !== 'Escape') return;
   event.preventDefault();
   event.stopPropagation();
   if (submenuOpen.value) {
      closeSubmenuNow();
      focusSubmenuTrigger();
      return;
   }
   closeSettings(true);
}

function onWindowScroll(event: Event) {
   if (!settingsOpen.value) return;
   const target = event.target;
   if (target instanceof Element && target.closest('[data-sidebar-settings]')) {
      return;
   }
   closeSettings();
}

watch(
   settingsOpen,
   (open) => {
      if (open) {
         document.addEventListener('pointerdown', onOutsidePointer);
         document.addEventListener('keydown', onDocumentKeydown, true);
         window.addEventListener('resize', updateSettingsPosition);
         window.addEventListener('scroll', onWindowScroll, {
            capture: true,
            passive: true,
         });
         return;
      }
      document.removeEventListener('pointerdown', onOutsidePointer);
      document.removeEventListener('keydown', onDocumentKeydown, true);
      window.removeEventListener('resize', updateSettingsPosition);
      window.removeEventListener('scroll', onWindowScroll, true);
   },
   { flush: 'post' }
);

watch(
   () => route.path,
   () => closeSettings()
);

onUnmounted(() => {
   closeSettings();
   document.removeEventListener('pointerdown', onOutsidePointer);
   document.removeEventListener('keydown', onDocumentKeydown, true);
   window.removeEventListener('resize', updateSettingsPosition);
   window.removeEventListener('scroll', onWindowScroll, true);
});
</script>

<template>
   <aside class="workspace__sidebar sidebar">
      <div class="workspace__sidebar-header">
         <button
            type="button"
            class="button workspace__collapse-btn"
            :aria-label="collapsed ? 'Развернуть меню' : 'Свернуть меню'"
            @click="collapsed = !collapsed"
         >
            <i class="icon-menu icon" aria-hidden="true" />
         </button>
         <RouterLink
            class="workspace__brand"
            :class="{ 'is-hidden': collapsed }"
            :to="{ name: 'dashboard' }"
         >
            <span class="workspace__brand-name">Crystal CRM</span>
         </RouterLink>
      </div>

      <nav class="sidebar__nav workspace__nav">
         <div class="sidebar__section">
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/overview'),
               }"
               :to="{ name: 'overview' }"
               aria-label="Обзор"
            >
               <i class="pi pi-chart-bar" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Обзор</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{ 'workspace__nav-item--active': isCurrentSection('/') }"
               :to="{ name: 'dashboard' }"
               aria-label="Рабочий стол"
            >
               <i class="pi pi-th-large" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Рабочий стол</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/companies'),
               }"
               :to="{ name: 'companies' }"
               aria-label="Компании"
            >
               <i class="pi pi-building" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Компании</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/contacts'),
               }"
               :to="{ name: 'contacts' }"
               aria-label="Контакты"
            >
               <i class="pi pi-users" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Контакты</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/leads'),
               }"
               :to="{ name: 'leads' }"
               aria-label="Лиды"
            >
               <i class="pi pi-inbox" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Лиды</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/deals'),
               }"
               :to="{ name: 'deals' }"
               aria-label="Сделки"
            >
               <i class="pi pi-shopping-cart" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Сделки</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/pipelines'),
               }"
               :to="{ name: 'pipelines' }"
               aria-label="Воронки"
            >
               <i class="pi pi-sitemap" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Воронки</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/tasks'),
               }"
               :to="{ name: 'tasks' }"
               aria-label="Задачи"
            >
               <i class="pi pi-check-square" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Задачи</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active':
                     isCurrentSection('/activities'),
               }"
               :to="{ name: 'activities' }"
               aria-label="Активности"
            >
               <i class="pi pi-history" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Активности</span>
            </RouterLink>
            <RouterLink
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active': isCurrentSection('/warehouse'),
               }"
               v-if="warehouseAccess.canView"
               :to="{ name: 'warehouse-documents', query: { kind: 'receipt' } }"
               aria-label="Складской учёт"
            >
               <i class="icon icon-warehouse" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Складской учёт</span>
            </RouterLink>
            <RouterLink
               v-if="authStore.isPlatformOperator"
               class="workspace__nav-item"
               :class="{
                  'workspace__nav-item--active':
                     isCurrentSection('/platform/tdm'),
               }"
               :to="{ name: 'platform-tdm' }"
               aria-label="Базы организаций — администрирование платформы"
            >
               <i class="icon icon-database" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Базы организаций</span>
            </RouterLink>
         </div>
         <div class="sidebar__section">
            <button
               v-if="canManageProducts"
               type="button"
               data-sidebar-settings
               data-sidebar-settings-trigger
               class="button workspace__nav-item workspace__settings-trigger"
               :class="{
                  'workspace__nav-item--active':
                     settingsOpen || isCurrentSection('/platform/products'),
               }"
               aria-label="Настройки"
               :aria-expanded="settingsOpen"
               aria-controls="sidebar-settings-panel"
               @click="toggleSettings"
               @keydown.down.prevent="openSettings"
            >
               <i class="pi pi-cog" aria-hidden="true" />
               <span :class="{ 'is-hidden': collapsed }">Настройки</span>
            </button>
            <button
               class="button button--danger workspace__nav-item workspace__settings-trigger subscription"
               type="button"
               disabled
               title="Тариф — скоро"
            >
               <i class="icon icon-bulb"></i>
               <span :class="{ 'is-hidden': collapsed }">Обновить тариф</span>
            </button>
         </div>
      </nav>

      <Teleport to="body">
         <Transition
            name="header-profile"
            @before-enter="prepareSettingsEnter"
            @before-leave="prepareSettingsLeave"
         >
            <div
               v-if="settingsOpen"
               id="sidebar-settings-panel"
               data-sidebar-settings
               data-sidebar-settings-panel
               class="workspace__settings-menu"
               :style="settingsMenuStyle"
               role="region"
               aria-label="Настройки"
               @mouseenter="cancelSubmenuClose"
               @mouseleave="scheduleSubmenuClose"
            >
               <div
                  class="workspace__settings-group"
                  @mouseenter="closeSubmenuNow"
               >
                  <RouterLink
                     v-if="canManageProducts"
                     data-settings-autofocus
                     class="button workspace__settings-item"
                     :class="{
                        'workspace__settings-item--active':
                           isCurrentSection('/platform/products'),
                     }"
                     :to="{ name: 'platform-products' }"
                     @click="closeSettings()"
                  >
                     <span>Инструменты</span>
                  </RouterLink>
                  <button
                     type="button"
                     class="button workspace__settings-item"
                     disabled
                     title="Настройки мессенджера — скоро"
                  >
                     <span>Настройки мессенджера</span>
                  </button>
                  <button
                     type="button"
                     class="button workspace__settings-item"
                     disabled
                     title="Сменить главный инструмент — скоро"
                  >
                     <span>Сменить главный инструмент</span>
                  </button>
                  <button
                     type="button"
                     class="button workspace__settings-item"
                     disabled
                     title="Пригласить сотрудников — скоро"
                  >
                     <span>Пригласить сотрудников</span>
                  </button>
               </div>

               <div class="workspace__settings-divider" role="separator"></div>

               <div class="workspace__settings-group">
                  <button
                     type="button"
                     data-settings-submenu-trigger
                     class="button workspace__settings-item"
                     :class="{ 'workspace__settings-item--open': submenuOpen }"
                     :aria-expanded="submenuOpen"
                     aria-controls="sidebar-settings-submenu"
                     @click="openSubmenu"
                     @mouseenter="openSubmenu"
                     @focus="openSubmenu"
                     @keydown.right.prevent="onSubmenuKeydownRight"
                  >
                     <span>Настройка левого меню</span>
                     <i class="pi pi-chevron-right" aria-hidden="true"></i>
                  </button>
               </div>

               <div class="workspace__settings-divider" role="separator"></div>

               <div
                  class="workspace__settings-group"
                  @mouseenter="closeSubmenuNow"
               >
                  <button
                     type="button"
                     class="button workspace__settings-item"
                     disabled
                     title="Карта сайта — скоро"
                  >
                     <span>Карта сайта</span>
                  </button>
                  <button
                     type="button"
                     class="button workspace__settings-item"
                     disabled
                     title="Помощь — скоро"
                  >
                     <span>Помощь</span>
                  </button>
               </div>
            </div>
         </Transition>

         <Transition
            name="header-profile"
            @before-enter="prepareSettingsEnter"
            @before-leave="prepareSettingsLeave"
         >
            <div
               v-if="settingsOpen && submenuOpen"
               id="sidebar-settings-submenu"
               data-sidebar-settings
               data-sidebar-settings-submenu
               class="workspace__settings-menu workspace__settings-menu--submenu"
               :style="submenuMenuStyle"
               role="region"
               aria-label="Настройка левого меню"
               @mouseenter="cancelSubmenuClose"
               @mouseleave="scheduleSubmenuClose"
            >
               <button
                  type="button"
                  class="button workspace__settings-item"
                  disabled
                  title="Настроить пункты — скоро"
               >
                  <span>Настроить пункты</span>
               </button>
               <button
                  type="button"
                  class="button workspace__settings-item"
                  data-settings-submenu-action
                  @click="toggleSidebarCollapsed"
               >
                  <span>{{
                     collapsed ? 'Развернуть меню' : 'Свернуть меню'
                  }}</span>
               </button>
               <button
                  type="button"
                  class="button workspace__settings-item"
                  disabled
                  title="Добавить ссылку в меню — скоро"
               >
                  <span>Добавить ссылку в меню</span>
               </button>
               <button
                  type="button"
                  class="button workspace__settings-item"
                  disabled
                  title="Установить моё меню для всех — скоро"
               >
                  <span>Установить моё меню для всех</span>
               </button>
               <button
                  type="button"
                  class="button workspace__settings-item"
                  disabled
                  title="Вернуть меню по умолчанию — скоро"
               >
                  <span>Вернуть меню по умолчанию</span>
               </button>
            </div>
         </Transition>
      </Teleport>
   </aside>
</template>
