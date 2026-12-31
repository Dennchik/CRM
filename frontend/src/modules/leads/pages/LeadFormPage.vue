<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ArchiveRestoreAction from '@/core/ArchiveRestoreAction.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import EntityActivitiesPanel from '@/modules/activities/components/EntityActivitiesPanel.vue';
import RelationshipPanel from '@/modules/relationships/components/RelationshipPanel.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import type { Lead, LeadPayload, LeadStatus } from '@/modules/leads/types';
import { LEAD_STATUS_OPTIONS } from '@/modules/leads/types';

const route = useRoute();
const router = useRouter();
const leadId = computed(() => route.params.id as string | undefined);
const isEdit = computed(() => Boolean(leadId.value));

const title = ref('');
const archivedAt = ref<string | null>(null);
const isArchived = computed(() => archivedAt.value !== null);
const status = ref<LeadStatus>('new');
const companyId = ref<string | null>(null);
const contactId = ref<string | null>(null);
const source = ref('');
const comment = ref('');
const error = ref('');
const loading = ref(false);
// Пока карточка не загружена, отправка пустыми полями затёрла бы данные.
const initialLoading = ref(true);
const loadError = ref('');
const currentValues = computed(() => JSON.stringify([title.value, status.value, companyId.value, contactId.value, source.value, comment.value]));
const savedValues = ref(currentValues.value);
useUnsavedChanges(() => !initialLoading.value && !loadError.value && currentValues.value !== savedValues.value);

async function loadCard() {
   initialLoading.value = true;
   loadError.value = '';
   try {
      if (leadId.value) {
         const { data } = await api.get<Lead>(`/leads/${leadId.value}`);
         title.value = data.title;
         archivedAt.value = data.archived_at;
         status.value = data.status;
         companyId.value = data.company_id;
         contactId.value = data.contact_id;
         source.value = data.source ?? '';
         comment.value = data.comment ?? '';
      }
      savedValues.value = currentValues.value;
   } catch (e) {
      loadError.value = extractApiError(e);
   } finally {
      initialLoading.value = false;
   }
}

onMounted(loadCard);

async function submit() {
   if (initialLoading.value || loadError.value || isArchived.value) return;
   error.value = '';
   loading.value = true;
   const submittedValues = currentValues.value;
   const payload: LeadPayload = {
      title: title.value,
      status: status.value,
      company_id: companyId.value,
      contact_id: contactId.value,
      source: source.value || null,
      comment: comment.value || null,
   };
   try {
      if (leadId.value) {
         await api.patch(`/leads/${leadId.value}`, payload);
      } else {
         await api.post('/leads', payload);
      }
      savedValues.value = submittedValues;
      await router.push({ name: 'leads' });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}
</script>

<template>
   <section class="lead-form">
      <h1 class="lead-form__title">{{ isEdit ? 'Карточка лида' : 'Новый лид' }}</h1>
      <div class="lead-form__body" :aria-busy="initialLoading">
         <div v-if="loadError" role="alert">
            <p>{{ loadError }}</p>
            <button class="button button--primary" type="button" @click="loadCard"><span>Повторить загрузку</span></button>
         </div>
         <form v-else-if="!initialLoading" class="lead-form__form" @submit.prevent="submit">
         <p v-if="error" role="alert" class="lead-form__error">{{ error }}</p>
         <label class="lead-form__field">
            <span class="lead-form__label">Название *</span>
            <InputText v-model="title" required fluid />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Статус</span>
            <CustomSelect
               v-model="status" accessible-label="Статус лида"
               :options="LEAD_STATUS_OPTIONS"
               option-label="label"
               option-value="value"
               fluid
            />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Компания</span>
            <EntitySelect v-model="companyId" endpoint="/companies" label-field="name" sort-by="name" accessible-label="Компания лида" placeholder="Не выбрана" show-clear />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Контакт</span>
            <EntitySelect v-model="contactId" endpoint="/contacts" label-field="full_name" sort-by="full_name" accessible-label="Контакт лида" placeholder="Не выбран" show-clear />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Источник</span>
            <InputText v-model="source" placeholder="Сайт, звонок, выставка…" fluid />
         </label>
         <label class="lead-form__field">
            <span class="lead-form__label">Комментарий</span>
            <Textarea v-model="comment" rows="4" fluid />
         </label>
         <div class="lead-form__actions">
            <button class="button button--primary" type="submit" :disabled="(loading || initialLoading || isArchived)" :aria-busy="loading || initialLoading"><span>{{ isEdit ? 'Сохранить' : 'Создать' }}</span> <i v-if="loading || initialLoading" class="pi pi-spin pi-spinner" aria-hidden="true"></i></button>
            <ArchiveRestoreAction v-if="isEdit" v-model:archived-at="archivedAt" endpoint="/leads" :entity-id="leadId" entity-name="лид" />
            <button class="button button--primary" type="button" @click="router.push({ name: 'leads' })"><span>Отмена</span></button>
         </div>
         </form>
         <ContentPreloader :loading="initialLoading" overlay label="Загрузка карточки…" />
      </div>
      <RelationshipPanel
         v-if="isEdit && !initialLoading && !loadError"
         product-code="crm"
         entity-type="lead"
         :entity-id="leadId"
         :is-archived="isArchived"
      />
      <EntityActivitiesPanel v-if="isEdit && !initialLoading && !loadError" entity-type="lead" :entity-id="leadId" />
   </section>
</template>
