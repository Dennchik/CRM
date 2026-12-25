<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import Textarea from 'primevue/textarea';
import CustomSelect from '@/core/CustomSelect.vue';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import type {
   TaskPriority,
   TaskStatus,
   TaskTemplate,
   TaskTemplatePayload,
} from '@/modules/tasks/types';
import {
   TASK_PRIORITY_OPTIONS,
   TASK_STATUS_OPTIONS,
} from '@/modules/tasks/types';

const route = useRoute();
const router = useRouter();
const templateId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(templateId.value));

const name = ref('');
const title = ref('');
const description = ref('');
const status = ref<TaskStatus>('open');
const priority = ref<TaskPriority>('normal');
const error = ref('');
const loading = ref(false);
const fieldErrors = reactive({ name: '', title: '' });
const currentValues = computed(() =>
   JSON.stringify([name.value, title.value, description.value, status.value, priority.value])
);
const savedValues = ref(currentValues.value);
useUnsavedChanges(
   () =>
      !initialLoading.value &&
      !loadError.value &&
      currentValues.value !== savedValues.value
);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(isEdit.value);
const loadError = ref('');

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   if (!templateId.value) {
      initialLoading.value = false;
      return;
   }
   try {
      const { data } = await api.get<TaskTemplate>(
         `/task-templates/${templateId.value}`
      );
      name.value = data.name;
      title.value = data.title;
      description.value = data.description ?? '';
      status.value = data.status;
      priority.value = data.priority;
      savedValues.value = currentValues.value;
   } catch (e) {
      loadError.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
}

onMounted(loadCard);

async function submit() {
   if (initialLoading.value || loadError.value) return;
   error.value = '';
   fieldErrors.name = name.value.trim() ? '' : 'Укажите название шаблона.';
   fieldErrors.title = title.value.trim() ? '' : 'Укажите название задачи.';
   if (fieldErrors.name || fieldErrors.title) {
      await nextTick();
      const field = fieldErrors.name ? 'name' : 'title';
      document
         .querySelector<HTMLInputElement>(
            `[data-template-form] [data-template-field="${field}"]`
         )
         ?.focus();
      return;
   }
   loading.value = true;
   const submittedValues = currentValues.value;
   const payload: TaskTemplatePayload = {
      name: name.value.trim(),
      title: title.value.trim(),
      description: description.value.trim() || null,
      status: status.value,
      priority: priority.value,
   };
   try {
      if (templateId.value) {
         await api.patch(`/task-templates/${templateId.value}`, payload);
      } else {
         await api.post('/task-templates', payload);
      }
      savedValues.value = submittedValues;
      await router.push({ name: 'task-templates' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="task-template-form">
      <h1 class="task-template-form__title">
         {{ isEdit ? 'Карточка шаблона' : 'Новый шаблон' }}
      </h1>
      <div class="task-template-form__body" :aria-busy="initialLoading">
         <div v-if="loadError" role="alert">
            <p>{{ loadError }}</p>
            <button
               class="button button--primary"
               type="button"
               @click="loadCard"
            >
               <span>Повторить загрузку</span>
            </button>
         </div>
         <form
            v-else-if="!initialLoading"
            data-template-form
            class="task-template-form__form"
            novalidate
            @submit.prevent="submit"
         >
            <p v-if="error" class="task-template-form__error" role="alert">
               {{ error }}
            </p>
            <p class="task-template-form__hint">
               Поля со звёздочкой обязательны. Шаблон подставляет название,
               описание, статус и приоритет новой задачи.
            </p>
            <label class="task-template-form__field">
               <span class="task-template-form__label"
                  >Название шаблона *</span
               >
               <InputText
                  v-model="name"
                  data-template-field="name"
                  name="name"
                  required
                  maxlength="200"
                  :disabled="initialLoading"
                  :aria-invalid="!!fieldErrors.name"
                  :aria-describedby="
                     fieldErrors.name ? 'task-template-name-error' : undefined
                  "
                  fluid
                  @input="fieldErrors.name = ''"
               />
               <span
                  v-if="fieldErrors.name"
                  id="task-template-name-error"
                  class="task-template-form__error"
                  role="alert"
                  >{{ fieldErrors.name }}</span
               >
            </label>
            <label class="task-template-form__field">
               <span class="task-template-form__label">Название задачи *</span>
               <InputText
                  v-model="title"
                  data-template-field="title"
                  name="title"
                  required
                  maxlength="200"
                  :disabled="initialLoading"
                  :aria-invalid="!!fieldErrors.title"
                  :aria-describedby="
                     fieldErrors.title
                        ? 'task-template-title-error'
                        : undefined
                  "
                  fluid
                  @input="fieldErrors.title = ''"
               />
               <span
                  v-if="fieldErrors.title"
                  id="task-template-title-error"
                  class="task-template-form__error"
                  role="alert"
                  >{{ fieldErrors.title }}</span
               >
            </label>
            <label class="task-template-form__field">
               <span class="task-template-form__label">Описание</span>
               <Textarea
                  v-model="description"
                  name="description"
                  rows="3"
                  maxlength="4000"
                  :disabled="initialLoading"
                  fluid
               />
            </label>
            <div class="task-template-form__row">
               <label class="task-template-form__field">
                  <span class="task-template-form__label">Статус</span>
                  <CustomSelect
                     v-model="status"
                     accessible-label="Статус задачи по шаблону"
                     :options="TASK_STATUS_OPTIONS"
                     option-label="label"
                     option-value="value"
                     fluid
                  />
               </label>
               <label class="task-template-form__field">
                  <span class="task-template-form__label">Приоритет</span>
                  <CustomSelect
                     v-model="priority"
                     accessible-label="Приоритет задачи по шаблону"
                     :options="TASK_PRIORITY_OPTIONS"
                     option-label="label"
                     option-value="value"
                     fluid
                  />
               </label>
            </div>
            <div class="task-template-form__actions">
               <button
                  class="button button--primary"
                  type="submit"
                  :disabled="loading || initialLoading"
                  :aria-busy="loading || initialLoading"
               >
                  <span>{{ isEdit ? 'Сохранить' : 'Создать' }}</span>
                  <i
                     v-if="loading || initialLoading"
                     class="pi pi-spin pi-spinner"
                     aria-hidden="true"
                  ></i>
               </button>
               <button
                  class="button"
                  type="button"
                  @click="router.push({ name: 'task-templates' })"
               >
                  <span>Отмена</span>
               </button>
            </div>
         </form>
         <ContentPreloader
            :loading="initialLoading"
            overlay
            label="Загрузка карточки…"
         />
      </div>
   </section>
</template>
