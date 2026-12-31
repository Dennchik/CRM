<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { useAppStore } from '@/stores/app';
import { useAuthStore } from '@/stores/auth';
import { ROLE_LABELS, otherOrganizations } from '@/modules/auth/types';
import WarehouseNavigation from '@/modules/warehouse/components/WarehouseNavigation.vue';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import { productRoutePolicies } from '@/modules/platform/productRoutes';
import CreateOrganizationDialog from '@/modules/auth/components/CreateOrganizationDialog.vue';

const emit = defineEmits<{ openProfileSettings: [] }>();

const appStore = useAppStore();
const authStore = useAuthStore();
const productAccess = useProductAccessStore();
const router = useRouter();
const route = useRoute();
const profileOpen = shallowRef(false);
const switchingOrganization = shallowRef(false);
const createOrganizationOpen = shallowRef(false);
const timeFormatter = new Intl.DateTimeFormat('ru-RU', {
   hour: '2-digit',
   minute: '2-digit',
});
const currentTime = shallowRef(timeFormatter.format(new Date()));
let clockInterval: ReturnType<typeof setInterval> | undefined;

const roleLabel = computed(
   () => ROLE_LABELS[authStore.currentMembership?.role_code ?? ''] ?? 'Участник'
);
const otherMemberships = computed(() =>
   otherOrganizations(authStore.memberships, authStore.tenantId)
);
const initials = computed(() => {
   const words =
      authStore.user?.full_name.trim().split(/\s+/).filter(Boolean) ?? [];
   return (
      words
         .slice(0, 2)
         .map((word) => Array.from(word)[0] ?? '')
         .join('')
         .toLocaleUpperCase() || 'П'
   );
});
const sectionLabel = computed(() => {
   const section = route.path.split('/')[1];
   const labels: Record<string, string> = {
      '': 'Рабочий стол',
      overview: 'Обзор',
      platform: 'Администрирование платформы',
      companies: 'Компании',
      contacts: 'Контакты',
      leads: 'Лиды',
      deals: 'Сделки',
      pipelines: 'Воронки',
      tasks: 'Задачи',
      activities: 'Активности',
      warehouse: 'Складской учёт',
   };
   return labels[section ?? ''] ?? 'Рабочее пространство';
});
const sectionKey = computed(() => route.path.split('/')[1] ?? '');
const sectionMenus: Record<
   string,
   { label: string; route?: string; section?: string }[]
> = {
   warehouse: [
      { label: 'Склады', route: 'warehouse-warehouses' },
      { label: 'Товары', route: 'warehouse-products' },
      { label: 'Остатки', route: 'warehouse-stock' },
      { label: 'Документы', route: 'warehouse-documents' },
   ],
   platform: [
      { label: 'Базы организаций', route: 'platform-tdm', section: 'platform' },
   ],
   tasks: [
      { label: 'Задачи', route: 'tasks', section: 'tasks' },
      { label: 'Проекты' },
      { label: 'Потоки' },
      { label: 'Скрам' },
      { label: 'Руковожу' },
      { label: 'Эффективность' },
      { label: 'Аналитика' },
      { label: 'Шаблоны', route: 'task-templates', section: 'task-templates' },
      { label: 'Корзина' },
      { label: 'Ещё' },
   ],
   deals: [
      { label: 'Сделки', route: 'deals', section: 'deals' },
      { label: 'Воронки', route: 'pipelines', section: 'pipelines' },
      { label: 'Аналитика' },
      { label: 'Документы' },
   ],
   pipelines: [
      { label: 'Сделки', route: 'deals', section: 'deals' },
      { label: 'Воронки', route: 'pipelines', section: 'pipelines' },
   ],
   companies: [
      { label: 'Компании', route: 'companies', section: 'companies' },
      { label: 'Контакты', route: 'contacts', section: 'contacts' },
      { label: 'Лиды', route: 'leads', section: 'leads' },
      { label: 'Сделки', route: 'deals', section: 'deals' },
   ],
   contacts: [
      { label: 'Компании', route: 'companies', section: 'companies' },
      { label: 'Контакты', route: 'contacts', section: 'contacts' },
      { label: 'Лиды', route: 'leads', section: 'leads' },
   ],
   leads: [
      { label: 'Компании', route: 'companies', section: 'companies' },
      { label: 'Контакты', route: 'contacts', section: 'contacts' },
      { label: 'Лиды', route: 'leads', section: 'leads' },
   ],
   activities: [
      { label: 'Задачи', route: 'tasks', section: 'tasks' },
      { label: 'Активности', route: 'activities', section: 'activities' },
   ],
   overview: [
      { label: 'Обзор', route: 'overview', section: 'overview' },
      { label: 'Рабочий стол', route: 'dashboard', section: '' },
   ],
   '': [
      { label: 'Рабочий стол', route: 'dashboard', section: '' },
      { label: 'Обзор', route: 'overview', section: 'overview' },
   ],
};
const sectionNavigation = computed(() => {
   const policy = productRoutePolicies[String(route.name)];
   if (
      policy &&
      !productAccess.hasPermission(policy.product, policy.permission)
   )
      return [];
   return (
      sectionMenus[sectionKey.value] ?? [{ label: sectionLabel.value }]
   ).flatMap((item) => {
      if (!item.route) return [item];
      if (item.route === 'platform-tdm')
         return authStore.isPlatformOperator ? [item] : [];
      if (!productRoutePolicies[item.route]) return [item];
      const entry = productAccess.navigation.find(
         (entry) => entry.name === item.route
      );
      return entry ? [{ ...item, label: entry.label }] : [];
   });
});

function isSectionNavActive(item: { route?: string; section?: string }) {
   const name = typeof route.name === 'string' ? route.name : '';
   if (
      name === 'task-templates' ||
      name === 'task-template-create' ||
      name === 'task-template-edit'
   )
      return item.route === 'task-templates';
   if (name === 'tasks' || name === 'task-create' || name === 'task-edit')
      return item.route === 'tasks';
   if (sectionKey.value === 'warehouse') {
      const subsection = route.path.split('/')[2];
      return item.route === `warehouse-${subsection}`;
   }
   return item.section === sectionKey.value;
}

function closeProfile(restoreFocus = false) {
   profileOpen.value = false;
   if (restoreFocus)
      document
         .querySelector<HTMLButtonElement>('[data-header-profile-trigger]')
         ?.focus();
}

function openProfileSettings() {
   closeProfile();
   emit('openProfileSettings');
}

function prepareProfileEnter(element: Element) {
   element.removeAttribute('inert');
}

function prepareProfileLeave(element: Element) {
   element.setAttribute('inert', '');
}

function onProfileEscape(event: KeyboardEvent) {
   event.stopPropagation();
   closeProfile(true);
}

function onOutsidePointer(event: PointerEvent) {
   const profileArea = document.querySelector<HTMLElement>(
      '[data-header-profile]'
   );
   if (
      profileOpen.value &&
      event.target instanceof Node &&
      !profileArea?.contains(event.target)
   ) {
      closeProfile();
   }
}

onMounted(() => {
   document.addEventListener('pointerdown', onOutsidePointer);
   currentTime.value = timeFormatter.format(new Date());
   clockInterval = setInterval(() => {
      currentTime.value = timeFormatter.format(new Date());
   }, 1000);
});
onUnmounted(() => {
   document.removeEventListener('pointerdown', onOutsidePointer);
   clearInterval(clockInterval);
});
watch(
   () => route.path,
   () => closeProfile()
);

async function leaveCurrentPage() {
   if (router.currentRoute.value.name === 'dashboard') return true;
   const failure = await router.push({ name: 'dashboard' });
   return !failure;
}

async function onTenantChange(tenantId: string) {
   if (
      switchingOrganization.value ||
      !otherMemberships.value.some((item) => item.tenant_id === tenantId)
   )
      return;
   switchingOrganization.value = true;
   try {
      if (!(await leaveCurrentPage())) return;
      if (!otherMemberships.value.some((item) => item.tenant_id === tenantId))
         return;
      authStore.setTenant(tenantId);
      closeProfile();
   } finally {
      switchingOrganization.value = false;
   }
}

function openCreateOrganization() {
   closeProfile();
   createOrganizationOpen.value = true;
}

async function logout() {
   if (!(await leaveCurrentPage())) return;
   await authStore.logout();
   router.push({ name: 'login' });
}
</script>

<template>
   <header class="header" :class="{ 'header--tasks': sectionKey === 'tasks' }">
      <nav
         class="header__section-nav"
         :aria-label="`Навигация: ${sectionLabel}`"
      >
         <WarehouseNavigation
            v-if="
               sectionKey === 'warehouse' &&
               productAccess.hasPermission('warehouse', 'warehouse.view')
            "
         />
         <template v-else-if="sectionKey !== 'warehouse'">
            <template v-for="item in sectionNavigation" :key="item.label">
               <RouterLink
                  v-if="item.route"
                  class="header__section-link"
                  :class="{
                     'header__section-link--active': isSectionNavActive(item),
                  }"
                  :to="{ name: item.route }"
                  >{{ item.label }}</RouterLink
               >
               <button
                  v-else
                  class="button header__section-link"
                  type="button"
                  disabled
                  :title="`${item.label} — скоро`"
               >
                  <span>{{ item.label }}</span>
               </button>
            </template>
         </template>
      </nav>
      <div class="header__section-tools">
         <span class="header__section-brand">Crystal CRM</span>
         <button
            class="button header__section-tool"
            type="button"
            disabled
            title="Пригласить — скоро"
         >
            <span>Пригласить</span>
         </button>
         <button
            class="button button--danger header__section-tool"
            type="button"
            disabled
            title="Тариф — скоро"
         >
            <span>Обновить тариф</span>
         </button>
         <button
            class="button header__section-tool"
            type="button"
            disabled
            title="Помощь — скоро"
         >
            <span>Помощь</span>
         </button>
      </div>

      <div
         v-if="authStore.user"
         data-header-profile
         class="header__profile"
         @keydown.esc.capture="onProfileEscape"
      >
         <div class="header__account">
            <div class="header__account-time">
               <i class="icon-stop-watch icon"></i>
               <span>
                  {{ currentTime }}
               </span>
            </div>
            <!--             <span class="header__account-role">{{ roleLabel }}</span> -->
         </div>
         <button
            data-header-profile-trigger
            type="button"
            class="button header__profile-trigger"
            :aria-expanded="profileOpen"
            :aria-controls="profileOpen ? 'header-profile-panel' : undefined"
            aria-label="Открыть меню пользователя"
            @click="profileOpen = !profileOpen"
         >
            <span class="header__avatar" aria-hidden="true"
               ><img
                  v-if="authStore.avatarUrl"
                  :src="authStore.avatarUrl"
                  alt=""
               /><template v-else>{{ initials }}</template></span
            >
         </button>

         <Transition
            name="header-profile"
            @before-enter="prepareProfileEnter"
            @before-leave="prepareProfileLeave"
         >
            <div
               v-if="profileOpen"
               id="header-profile-panel"
               class="header__panel"
               role="region"
               aria-label="Профиль пользователя"
            >
               <div class="header__identity">
                  <span class="header__identity-avatar" aria-hidden="true"
                     ><img
                        v-if="authStore.avatarUrl"
                        :src="authStore.avatarUrl"
                        alt=""
                     /><template v-else>{{ initials }}</template></span
                  >
                  <strong class="header__identity-name">{{
                     authStore.user.full_name
                  }}</strong>
                  <span class="header__identity-email">{{
                     authStore.user.email
                  }}</span>
                  <span class="header__identity-role">{{ roleLabel }}</span>
                  <span
                     v-if="authStore.currentMembership"
                     class="header__identity-organization"
                  >
                     {{ authStore.currentMembership.organization_name }}
                  </span>
               </div>

               <div
                  class="header__menu-section"
                  aria-label="Действия с аккаунтом"
               >
                  <button
                     type="button"
                     class="button header__future-action"
                     disabled
                  >
                     <i class="pi pi-mobile" aria-hidden="true"></i>
                     <span>Войти в аккаунт на телефоне</span>
                     <span class="header__future-label">Скоро</span>
                  </button>
                  <button
                     type="button"
                     class="button header__future-action"
                     disabled
                  >
                     <i class="pi pi-cog" aria-hidden="true"></i>
                     <span>Перейти в настройки аккаунта</span>
                     <span class="header__future-label">Скоро</span>
                  </button>
                  <button
                     type="button"
                     class="button header__future-action header__profile-settings"
                     @click="openProfileSettings"
                  >
                     <i class="pi pi-pencil" aria-hidden="true"></i>
                     <span>Настроить профиль</span>
                  </button>
               </div>

               <section
                  v-if="otherMemberships.length"
                  class="header__organizations"
                  aria-labelledby="header-other-organizations"
               >
                  <h2
                     id="header-other-organizations"
                     class="header__organizations-title"
                  >
                     Другие организации
                  </h2>
                  <ul class="header__organizations-list">
                     <li
                        v-for="membership in otherMemberships"
                        :key="membership.tenant_id"
                     >
                        <button
                           type="button"
                           class="button header__organization-option"
                           :disabled="switchingOrganization"
                           @click="onTenantChange(membership.tenant_id)"
                        >
                           <span
                              class="header__organization-icon"
                              aria-hidden="true"
                              ><i class="pi pi-building"></i
                           ></span>
                           <span class="header__organization-name">{{
                              membership.organization_name
                           }}</span>
                        </button>
                     </li>
                  </ul>
               </section>

               <div class="header__menu-section">
                  <button
                     type="button"
                     class="button header__future-action"
                     @click="openCreateOrganization"
                  >
                     <i class="pi pi-plus-circle" aria-hidden="true"></i>
                     <span>Создать организацию</span>
                  </button>
               </div>

               <div class="header__panel-footer">
                  <button
                     type="button"
                     class="button button--primary header__logout"
                     @click="logout"
                  >
                     <i class="pi pi-sign-out" aria-hidden="true"></i>
                     <span>Выйти из аккаунта</span>
                  </button>
               </div>
            </div>
         </Transition>
      </div>
      <span v-else class="header__version"
         >Foundation · {{ appStore.version }}</span
      >
   </header>
   <CreateOrganizationDialog
      v-if="createOrganizationOpen"
      @close="createOrganizationOpen = false"
   />
</template>
