<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ROLE_LABELS } from '@/modules/auth/types';
import { useAuthStore } from '@/stores/auth';

const emit = defineEmits<{ close: [] }>();
const authStore = useAuthStore();
const closeButton = ref<HTMLButtonElement | null>(null);
const initials = computed(
   () =>
      authStore.user?.full_name
         .trim()
         .split(/\s+/)
         .slice(0, 2)
         .map((word) => Array.from(word)[0] ?? '')
         .join('')
         .toLocaleUpperCase() || 'П'
);
const roleLabel = computed(
   () => ROLE_LABELS[authStore.currentMembership?.role_code ?? ''] ?? 'Участник'
);

onMounted(() => closeButton.value?.focus());
</script>

<template>
   <section
      class="profile-settings"
      role="region"
      aria-labelledby="profile-settings-title"
      @keydown.esc.stop="emit('close')"
   >
      <div class="profile-settings__surface">
         <header class="profile-settings__header">
            <div>
               <p class="profile-settings__eyebrow">Личный кабинет</p>
               <h1 id="profile-settings-title">Профиль</h1>
            </div>
            <button
               ref="closeButton"
               type="button"
               class="profile-settings__close"
               aria-label="Закрыть профиль"
               @click="emit('close')"
            >
               <i class="pi pi-times" aria-hidden="true"></i>
            </button>
         </header>

         <div v-if="authStore.user" class="profile-settings__layout">
            <div class="profile-settings__identity">
               <span class="profile-settings__avatar" aria-hidden="true">{{
                  initials
               }}</span>
               <h2>{{ authStore.user.full_name }}</h2>
               <p>{{ roleLabel }}</p>
            </div>

            <div class="profile-settings__details">
               <section class="profile-settings__card">
                  <h2>Контактная информация</h2>
                  <dl>
                     <div>
                        <dt>Имя</dt>
                        <dd>{{ authStore.user.full_name }}</dd>
                     </div>
                     <div>
                        <dt>Электронная почта</dt>
                        <dd>{{ authStore.user.email }}</dd>
                     </div>
                  </dl>
               </section>
               <section class="profile-settings__card">
                  <h2>Организация</h2>
                  <dl>
                     <div>
                        <dt>Название</dt>
                        <dd>
                           {{
                              authStore.currentMembership?.organization_name ??
                              'Не выбрана'
                           }}
                        </dd>
                     </div>
                     <div>
                        <dt>Роль</dt>
                        <dd>{{ roleLabel }}</dd>
                     </div>
                  </dl>
               </section>
            </div>
         </div>
      </div>
   </section>
</template>

<style lang="scss" scoped src="./profile-settings.scss"></style>
