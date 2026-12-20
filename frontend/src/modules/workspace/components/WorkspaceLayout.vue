<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { api } from '@/core/api';
import HeaderLayout from '@/layouts/HeaderLayout.vue';
import SidebarLayout from '@/layouts/SidebarLayout.vue';
import { useAuthStore } from '@/stores/auth';
import ProfileSettings from './ProfileSettings.vue';

const collapsed = ref(false);
const profileSettingsOpen = ref(false);
const route = useRoute();
const authStore = useAuthStore();
let presenceTimer: ReturnType<typeof setInterval> | undefined;
let mounted = false;
let updatingPresence = false;

async function updatePresence() {
   if (!mounted || !authStore.isAuthenticated || updatingPresence) return;
   updatingPresence = true;
   try {
      const { data } = await api.post<{ online: boolean }>('/auth/presence', undefined, { timeout: 10000 });
      if (mounted && authStore.isAuthenticated) authStore.presence = data.online ? 'online' : 'unknown';
   } catch {
      if (mounted) authStore.presence = 'unknown';
   } finally {
      updatingPresence = false;
   }
}

function onVisibilityChange() {
   if (document.visibilityState === 'visible') void updatePresence();
}

onMounted(() => {
   mounted = true;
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
   profileSettingsOpen.value = false;
   void nextTick(() => {
      document.querySelector<HTMLButtonElement>('[data-header-profile-trigger]')?.focus();
   });
}

watch(() => route.path, () => { profileSettingsOpen.value = false; });
</script>

<template>
   <div class="app">
      <a class="workspace__skip-link" href="#workspace-content"
         >Перейти к содержимому</a
      >
      <main class="main-content" :class="{ 'workspace--collapsed': collapsed }">
         <div class="main-content__content">
            <SidebarLayout v-model:collapsed="collapsed" />

            <div class="workspace">
               <div class="workspace__header">
                  <HeaderLayout @open-profile-settings="profileSettingsOpen = true" />
               </div>

               <div class="workspace__body" :inert="profileSettingsOpen || undefined">
                  <div
                     id="workspace-content"
                     class="workspace__content"
                     tabindex="-1"
                  >
                     <RouterView v-slot="{ Component, route }">
                        <component :is="Component" :key="route.path" />
                     </RouterView>
                  </div>
               </div>

               <Transition name="profile-window">
                  <ProfileSettings v-if="profileSettingsOpen" @close="closeProfileSettings" />
               </Transition>
            </div>

            <aside class="quick-access" aria-label="Быстрый доступ">
               <div class="quick-access__group">
                  <button type="button" class="button quick-access__item" aria-label="Уведомления — скоро" aria-disabled="true" title="Уведомления — скоро">
                     <i class="pi pi-bell" aria-hidden="true"></i>
                  </button>
                  <button type="button" class="button quick-access__item" aria-label="Каналы — скоро" aria-disabled="true" title="Каналы — скоро">
                     <i class="pi pi-comments" aria-hidden="true"></i>
                  </button>
               </div>
               <div class="quick-access__separator" aria-hidden="true"></div>
               <div class="quick-access__group">
                  <button type="button" class="button quick-access__item" aria-label="Проекты — скоро" aria-disabled="true" title="Проекты — скоро">
                     <i class="pi pi-folder" aria-hidden="true"></i>
                  </button>
                  <button type="button" class="button quick-access__item" aria-label="Заметки — скоро" aria-disabled="true" title="Заметки — скоро">
                     <i class="pi pi-bookmark" aria-hidden="true"></i>
                  </button>
                  <button type="button" class="button quick-access__item" aria-label="Новости компании — скоро" aria-disabled="true" title="Новости компании — скоро">
                     <i class="pi pi-megaphone" aria-hidden="true"></i>
                  </button>
                  <button type="button" class="button quick-access__item" aria-label="Общие чаты — скоро" aria-disabled="true" title="Общие чаты — скоро">
                     <i class="pi pi-comment" aria-hidden="true"></i>
                  </button>
                  <button type="button" class="button quick-access__item" aria-label="Техподдержка — скоро" aria-disabled="true" title="Техподдержка — скоро">
                     <i class="pi pi-question-circle" aria-hidden="true"></i>
                  </button>
               </div>
            </aside>
         </div>
      </main>
   </div>
</template>
