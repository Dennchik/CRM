<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue';

import { extractApiError } from '@/core/api';
import type { OrganizationProvisioningResponse } from '@/modules/auth/types';
import { useAuthStore } from '@/stores/auth';
import '@/scss/components/create-organization-dialog.scss';

const emit = defineEmits<{ close: [] }>();
const authStore = useAuthStore();
const dialog = ref<HTMLDialogElement | null>(null);
const saving = ref(false);
const checking = ref(false);
const error = ref('');
const result = ref<OrganizationProvisioningResponse | null>(null);
const generatedSlug = ref('');
const form = reactive({
   organization_name: '',
   organization_slug: '',
});

onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => {
   if (dialog.value?.open) dialog.value.close();
});

function close(force = false) {
   if (!force && (saving.value || checking.value)) return;
   dialog.value?.close();
   emit('close');
}

function handleClose() {
   close();
}

function slugify(value: string) {
   const transliteration: Record<string, string> = {
      а: 'a',
      б: 'b',
      в: 'v',
      г: 'g',
      д: 'd',
      е: 'e',
      ё: 'yo',
      ж: 'zh',
      з: 'z',
      и: 'i',
      й: 'y',
      к: 'k',
      л: 'l',
      м: 'm',
      н: 'n',
      о: 'o',
      п: 'p',
      р: 'r',
      с: 's',
      т: 't',
      у: 'u',
      ф: 'f',
      х: 'h',
      ц: 'ts',
      ч: 'ch',
      ш: 'sh',
      щ: 'shch',
      ъ: '',
      ы: 'y',
      ь: '',
      э: 'e',
      ю: 'yu',
      я: 'ya',
   };
   const normalized = Array.from(value.trim().toLocaleLowerCase('ru'))
      .map((character) => transliteration[character] ?? character)
      .join('');
   return normalized
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 80);
}

function onOrganizationNameInput() {
   if (
      !form.organization_slug ||
      form.organization_slug === generatedSlug.value
   ) {
      generatedSlug.value = slugify(form.organization_name);
      form.organization_slug = generatedSlug.value;
   }
}

async function createOrganization() {
   if (saving.value || result.value) return;
   const name = form.organization_name.trim();
   const slug = form.organization_slug.trim();
   if (name.length < 2) {
      error.value =
         'Название организации должно содержать не менее двух символов.';
      return;
   }
   if (!/^[a-z0-9][a-z0-9-]{2,79}$/.test(slug)) {
      error.value =
         'Идентификатор: от 3 до 80 символов, латинские буквы, цифры и дефис.';
      return;
   }

   saving.value = true;
   error.value = '';
   try {
      result.value = await authStore.createOrganization({
         organization_name: name,
         organization_slug: slug,
      });
   } catch (cause) {
      error.value = extractApiError(cause);
   } finally {
      saving.value = false;
   }
}

async function checkProvisioning() {
   if (!result.value || checking.value) return;
   checking.value = true;
   error.value = '';
   try {
      await authStore.fetchMe();
      const membership = authStore.user?.memberships.find(
         (item) => item.tenant_id === result.value?.id && item.is_active
      );
      if (!membership) {
         error.value =
            'Организация ещё создаётся. Проверьте готовность немного позже.';
         return;
      }
      authStore.setTenant(result.value.id);
      close(true);
   } catch (cause) {
      error.value = extractApiError(cause);
   } finally {
      checking.value = false;
   }
}
</script>

<template>
   <dialog
      ref="dialog"
      class="create-organization-dialog"
      aria-labelledby="create-organization-title"
      @cancel.prevent="handleClose"
      @click.self="handleClose"
   >
      <form
         class="create-organization-dialog__surface"
         @submit.prevent="createOrganization"
      >
         <header class="create-organization-dialog__header">
            <div>
               <p class="create-organization-dialog__eyebrow">
                  Crystal Platform
               </p>
               <h2 id="create-organization-title">Новая организация</h2>
            </div>
            <button
               class="button create-organization-dialog__close"
               type="button"
               aria-label="Закрыть"
               :disabled="saving || checking"
               @click="handleClose"
            >
               <i class="pi pi-times" aria-hidden="true"></i>
            </button>
         </header>

         <template v-if="!result">
            <p class="create-organization-dialog__description">
               Будет создано отдельное рабочее пространство с собственными
               участниками, продуктами и изолированными данными. Текущая
               организация останется без изменений.
            </p>

            <label class="create-organization-dialog__field">
               <span>Название организации</span>
               <input
                  v-model="form.organization_name"
                  type="text"
                  minlength="2"
                  maxlength="160"
                  autocomplete="organization"
                  required
                  :disabled="saving"
                  @input="onOrganizationNameInput"
               />
            </label>

            <label class="create-organization-dialog__field">
               <span>Идентификатор организации</span>
               <input
                  v-model="form.organization_slug"
                  type="text"
                  minlength="3"
                  maxlength="80"
                  pattern="[a-z0-9][a-z0-9-]{2,79}"
                  autocomplete="off"
                  spellcheck="false"
                  required
                  :disabled="saving"
               />
               <small
                  >Латинские буквы, цифры и дефис. Используется в адресации
                  организации.</small
               >
            </label>

            <p
               v-if="error"
               class="create-organization-dialog__error"
               role="alert"
            >
               {{ error }}
            </p>

            <footer class="create-organization-dialog__actions">
               <button
                  class="button button--primary"
                  type="submit"
                  :disabled="saving"
               >
                  {{ saving ? 'Запуск создания…' : 'Создать организацию' }}
               </button>
               <button
                  class="button"
                  type="button"
                  :disabled="saving"
                  @click="handleClose"
               >
                  Отмена
               </button>
            </footer>
         </template>

         <template v-else>
            <div class="create-organization-dialog__success" role="status">
               <i class="pi pi-check-circle" aria-hidden="true"></i>
               <h3>Создание запущено</h3>
               <p>
                  {{ result.name }} добавлена в Platform Core. Сейчас система
                  выделяет отдельную базу данных и подготавливает рабочее
                  пространство.
               </p>
            </div>
            <p
               v-if="error"
               class="create-organization-dialog__error"
               role="alert"
            >
               {{ error }}
            </p>
            <footer class="create-organization-dialog__actions">
               <button
                  class="button button--primary"
                  type="button"
                  :disabled="checking"
                  @click="checkProvisioning"
               >
                  {{ checking ? 'Проверка…' : 'Проверить готовность' }}
               </button>
               <button
                  class="button"
                  type="button"
                  :disabled="checking"
                  @click="handleClose"
               >
                  Закрыть
               </button>
            </footer>
         </template>
      </form>
   </dialog>
</template>
