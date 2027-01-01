<script setup lang="ts">
import { useMediaQuery } from '@vueuse/core';
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '@/core/api';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
import SidebarLayout from '@/layouts/SidebarLayout.vue';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import { productRoutePolicies } from '@/modules/platform/productRoutes';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ProfileSettings from './ProfileSettings.vue';
import WindowTaskbar from './WindowTaskbar.vue';
import MembershipDeactivationNotices from './MembershipDeactivationNotices.vue';

const isNarrowScreen = useMediaQuery('(width < 960px)');
const isCompactScreen = useMediaQuery('(width < 620px)');
const sidebarPreferenceKey = 'crystal:workspace:sidebar-collapsed:v1';

interface SidebarPreference {
   collapsed: boolean;
   isNarrowScreen: boolean;
}

function getSidebarPreference(): SidebarPreference | null {
   try {
      const storedPreference = localStorage.getItem(sidebarPreferenceKey);
      if (storedPreference === null) return null;

      // Старый формат учитываем только на широком экране:
      // сохранённое развёрнутое меню не должно отменять адаптивное сворачивание.
      if (storedPreference === 'true' || storedPreference === 'false') {
         return isNarrowScreen.value
            ? null
            : { collapsed: storedPreference === 'true', isNarrowScreen: false };
      }

      const preference: unknown = JSON.parse(storedPreference);
      if (
         typeof preference === 'object' &&
         preference !== null &&
         'collapsed' in preference &&
         'isNarrowScreen' in preference &&
         typeof preference.collapsed === 'boolean' &&
         typeof preference.isNarrowScreen === 'boolean'
      ) {
         return {
            collapsed: preference.collapsed,
            isNarrowScreen: preference.isNarrowScreen,
         };
      }
   } catch {
      // При недоступном или повреждённом хранилище используем адаптивное состояние.
   }
   return null;
}

const savedSidebarPreference = getSidebarPreference();
const manualCollapsed = ref<boolean | null>(
   savedSidebarPreference?.isNarrowScreen === isNarrowScreen.value
      ? savedSidebarPreference.collapsed
      : null
);

watch(isNarrowScreen, (narrow) => {
   const preference = getSidebarPreference();
   manualCollapsed.value =
      preference?.isNarrowScreen === narrow ? preference.collapsed : null;
});

const collapsed = computed({
   get: () => manualCollapsed.value ?? isNarrowScreen.value,
   set: (value: boolean) => {
      manualCollapsed.value = value;
      try {
         const preference: SidebarPreference = {
            collapsed: value,
            isNarrowScreen: isNarrowScreen.value,
         };
         localStorage.setItem(sidebarPreferenceKey, JSON.stringify(preference));
      } catch {
         // Ручное переключение продолжает работать, даже если хранилище недоступно.
      }
   },
});
const profileWindowState = ref<'closed' | 'open' | 'minimized'>('closed');
const restoringProfile = ref(false);
const profileCloseRequest = ref(0);
const minimizedWindows = computed(() =>
   profileWindowState.value === 'minimized' || restoringProfile.value
      ? [{ id: 'profile', title: 'Профиль' }]
      : []
);
let profileWindowRect: DOMRect | null = null;
let profileTaskRect: DOMRect | null = null;
const route = useRoute();
const authStore = useAuthStore();
const productAccess = useProductAccessStore();
const router = useRouter();
const productPolicy = computed(() => productRoutePolicies[String(route.name)]);
const productContentAllowed = computed(
   () =>
      !productPolicy.value ||
      productAccess.canOpen(
         productPolicy.value.product,
         productPolicy.value.permission
      )
);
watch(
   [() => productAccess.loading, productContentAllowed],
   ([loading, allowed]) => {
      if (!loading && !allowed && productPolicy.value)
         void router.replace({
            query: { returnTo: route.fullPath },
            name:
               productPolicy.value.product === 'warehouse'
                  ? 'warehouse-unavailable'
                  : 'product-unavailable',
         });
   }
);
let presenceTimer: ReturnType<typeof setInterval> | undefined;
let mounted = false;
let updatingPresence = false;

async function updatePresence() {
   if (!mounted || !authStore.isAuthenticated || updatingPresence) return;
   updatingPresence = true;
   try {
      const { data } = await api.post<{ online: boolean }>(
         '/auth/presence',
         undefined,
         { timeout: 10000 }
      );
      if (mounted && authStore.isAuthenticated)
         authStore.presence = data.online ? 'online' : 'unknown';
   } catch {
      if (mounted) authStore.presence = 'unknown';
   } finally {
      updatingPresence = false;
   }
}

function onVisibilityChange() {
   if (document.visibilityState === 'visible') {
      void updatePresence();
      void productAccess.load(true);
   }
}

function focusWorkspaceStart() {
   void nextTick(() => {
      if (profileWindowState.value !== 'open')
         document
            .querySelector<HTMLElement>('[data-workspace-focus-start]')
            ?.focus({ preventScroll: true });
   });
}

function skipToContent() {
   document.querySelector<HTMLElement>('[data-workspace-content]')?.focus();
}

onMounted(() => {
   mounted = true;
   focusWorkspaceStart();
   void updatePresence();
   presenceTimer = setInterval(() => void updatePresence(), 60000);
   document.addEventListener('visibilitychange', onVisibilityChange);
   window.addEventListener('online', updatePresence);
});

onUnmounted(() => {
   mounted = false;
   clearInterval(presenceTimer);
   document.removeEventListener('visibilitychange', onVisibilityChange);
   window.removeEventListener('online', updatePresence);
   authStore.presence = 'unknown';
});

function closeProfileSettings() {
   profileWindowState.value = 'closed';
   restoringProfile.value = false;
   void nextTick(() => {
      document
         .querySelector<HTMLButtonElement>('[data-header-profile-trigger]')
         ?.focus();
   });
}

function openProfileSettings() {
   if (profileWindowState.value === 'minimized' && profileWindowRect) {
      profileTaskRect =
         document
            .querySelector<HTMLElement>('[data-taskbar-window="profile"]')
            ?.getBoundingClientRect() ?? null;
      restoringProfile.value = profileTaskRect !== null;
   }
   profileWindowState.value = 'open';
   void nextTick(() => {
      document
         .querySelector<HTMLButtonElement>('[data-profile-close]')
         ?.focus();
   });
}

function minimizeProfileSettings() {
   restoringProfile.value = false;
   profileWindowState.value = 'minimized';
   void nextTick(() => {
      document
         .querySelector<HTMLButtonElement>('[data-taskbar-restore="profile"]')
         ?.focus();
   });
}

function restoreWindow(id: string) {
   if (id === 'profile' && profileWindowState.value === 'minimized')
      openProfileSettings();
}

function closeWindow(id: string) {
   if (id === 'profile' && profileWindowState.value === 'minimized')
      profileCloseRequest.value += 1;
}

function positionProfileMinimize(element: Element) {
   if (profileWindowState.value !== 'minimized') return;
   const surface = element.querySelector<HTMLElement>('[data-profile-surface]');
   const task = document.querySelector<HTMLElement>(
      '[data-taskbar-window="profile"]'
   );
   if (!surface || !task) return;
   const from = surface.getBoundingClientRect();
   const to = task.getBoundingClientRect();
   if (!from.width || !from.height) return;
   profileWindowRect = from;
   const root = element as HTMLElement;
   root.style.setProperty('--profile-minimize-x', `${to.left - from.left}px`);
   root.style.setProperty('--profile-minimize-y', `${to.top - from.top}px`);
   root.style.setProperty(
      '--profile-minimize-scale-x',
      String(to.width / from.width)
   );
   root.style.setProperty(
      '--profile-minimize-scale-y',
      String(to.height / from.height)
   );
}

function positionProfileRestore(element: Element) {
   if (!restoringProfile.value || !profileWindowRect || !profileTaskRect)
      return;
   const root = element as HTMLElement;
   root.style.setProperty(
      '--profile-restore-x',
      `${profileTaskRect.left - profileWindowRect.left}px`
   );
   root.style.setProperty(
      '--profile-restore-y',
      `${profileTaskRect.top - profileWindowRect.top}px`
   );
   root.style.setProperty(
      '--profile-restore-scale-x',
      String(profileTaskRect.width / profileWindowRect.width)
   );
   root.style.setProperty(
      '--profile-restore-scale-y',
      String(profileTaskRect.height / profileWindowRect.height)
   );
}

function finishProfileRestore() {
   restoringProfile.value = false;
   profileTaskRect = null;
}

watch(
   () => route.path,
   () => {
      if (profileWindowState.value === 'open') {
         profileWindowState.value = 'closed';
         restoringProfile.value = false;
      }
      focusWorkspaceStart();
   }
);
</script>

<template>
   <div data-workspace-focus-start class="app" tabindex="-1">
      <a
         class="app__skip-link"
         href="#workspace-content"
         @click.prevent="skipToContent"
         >Перейти к содержимому</a
      >
      <main class="main-content" :class="{ 'workspace--collapsed': collapsed }">
         <div class="main-content__content">
            <div class="main-content__sidebar">
               <SidebarLayout v-model:collapsed="collapsed" />
            </div>

            <div class="main-content__workspace">
               <div class="workspace">
                  <div class="workspace__header">
                     <HeaderLayout
                        @open-profile-settings="openProfileSettings"
                     />
                  </div>

                  <div
                     class="workspace__body"
                     :inert="profileWindowState === 'open' || undefined"
                  >
                     <div
                        id="workspace-content"
                        data-workspace-content
                        class="workspace__content"
                        :class="{
                           'workspace__content--transparent':
                              route.name === 'tasks',
                        }"
                        tabindex="-1"
                     >
                        <RouterView v-slot="{ Component, route: viewRoute }">
                           <Transition name="workspace__page" mode="out-in">
                              <div
                                 :key="viewRoute.path"
                                 class="workspace__page"
                              >
                                 <section class="workspace__section">
                                    <component
                                       v-if="productContentAllowed"
                                       :is="Component"
                                    />
                                    <ContentPreloader v-else :loading="true" />
                                 </section>
                              </div>
                           </Transition>
                        </RouterView>
                     </div>
                  </div>

                  <Transition
                     :name="
                        profileWindowState === 'minimized'
                           ? 'profile-minimize'
                           : restoringProfile
                             ? 'profile-restore'
                             : 'profile-window'
                     "
                     @before-enter="positionProfileRestore"
                     @after-enter="finishProfileRestore"
                     @before-leave="positionProfileMinimize"
                  >
                     <ProfileSettings
                        v-if="profileWindowState !== 'closed'"
                        v-show="profileWindowState === 'open'"
                        :minimized="profileWindowState === 'minimized'"
                        :close-request="profileCloseRequest"
                        @close="closeProfileSettings"
                        @minimize="minimizeProfileSettings"
                     />
                  </Transition>
               </div>
            </div>
            <button
               v-if="isCompactScreen && !collapsed"
               type="button"
               class="main-content__sidebar-backdrop"
               tabindex="-1"
               aria-hidden="true"
               @click="collapsed = true"
            />
            <div class="main-content__quick-access">
               <aside class="quick-access" aria-label="Быстрый доступ">
                  <div class="quick-access__group">
                     <MembershipDeactivationNotices />
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Каналы — скоро"
                        aria-disabled="true"
                        title="Каналы — скоро"
                     >
                        <i class="pi pi-comments" aria-hidden="true"></i>
                     </button>
                  </div>
                  <div class="quick-access__separator" aria-hidden="true"></div>
                  <div class="quick-access__group">
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Проекты — скоро"
                        aria-disabled="true"
                        title="Проекты — скоро"
                     >
                        <i class="pi pi-folder" aria-hidden="true"></i>
                     </button>
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Заметки — скоро"
                        aria-disabled="true"
                        title="Заметки — скоро"
                     >
                        <i class="pi pi-bookmark" aria-hidden="true"></i>
                     </button>
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Новости компании — скоро"
                        aria-disabled="true"
                        title="Новости компании — скоро"
                     >
                        <i class="pi pi-megaphone" aria-hidden="true"></i>
                     </button>
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Общие чаты — скоро"
                        aria-disabled="true"
                        title="Общие чаты — скоро"
                     >
                        <i class="pi pi-comment" aria-hidden="true"></i>
                     </button>
                     <button
                        type="button"
                        class="button quick-access__item"
                        aria-label="Техподдержка — скоро"
                        aria-disabled="true"
                        title="Техподдержка — скоро"
                     >
                        <i class="pi pi-question-circle" aria-hidden="true"></i>
                     </button>
                  </div>
               </aside>
            </div>

            <div class="main-content__window-taskbar">
               <WindowTaskbar
                  :windows="minimizedWindows"
                  @restore="restoreWindow"
                  @close="closeWindow"
               />
            </div>
         </div>
      </main>
   </div>
</template>
