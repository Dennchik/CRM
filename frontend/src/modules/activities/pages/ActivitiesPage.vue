<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue';
import SavedListViews from '@/components/SavedListViews.vue';
import { useAuthStore } from '@/stores/auth';
import CustomSelect from '@/core/CustomSelect.vue';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import { useListQuery } from '@/core/useListQuery';
import ContentPreloader from '@/core/ContentPreloader.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import { confirmAction } from '@/core/confirmation';
import type {
   Activity,
   ActivityKind,
   ActivityList,
   ActivityPayload,
} from '@/modules/activities/types';
import {
   ACTIVITY_KIND_LABELS,
   ACTIVITY_KIND_OPTIONS,
} from '@/modules/activities/types';

const auth = useAuthStore();
const items = ref<Activity[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const kindFilter = ref<ActivityKind | null>(null);
const dealFilter = ref<string | null>(null);
const newKind = ref<ActivityKind>('call');
const newDescription = ref('');
const newDealId = ref<string | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);
const saving = ref(false);
useUnsavedChanges(
   () =>
      Boolean(
         newDescription.value.trim() ||
         newDealId.value ||
         newKind.value !== 'call'
      ) || saving.value
);

let loadSequence = 0;
let loadController: AbortController | undefined;
async function load() {
   loadController?.abort();
   const request = ++loadSequence;
   const tenantId = auth.tenantId;
   if (!tenantId) {
      items.value = [];
      total.value = 0;
      loading.value = false;
      return;
   }
   const controller = new AbortController();
   loadController = controller;
   loading.value = true;
   const filtered = Boolean(kindFilter.value || dealFilter.value);
   error.value = '';
   try {
      const activitiesResponse = await api.get<ActivityList>('/activities', {
         signal: controller.signal,
         headers: { 'X-Tenant-ID': tenantId },
         params: {
            limit,
            offset: offset.value,
            kind: kindFilter.value || undefined,
            deal_id: dealFilter.value || undefined,
            sort_by: 'happened_at',
            order: 'desc',
         },
      });
      if (
         request !== loadSequence ||
         controller.signal.aborted ||
         tenantId !== auth.tenantId
      )
         return;
      items.value = activitiesResponse.data.items;
      hasAppliedFilters.value = filtered;
      total.value = activitiesResponse.data.total;
   } catch (e) {
      if (request === loadSequence && !controller.signal.aborted)
         error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

watch(
   () => auth.tenantId,
   () => {
      loadController?.abort();
      loadSequence += 1;
      items.value = [];
      total.value = 0;
      offset.value = 0;
      error.value = '';
      void load();
   },
   { flush: 'sync' }
);
onBeforeUnmount(() => {
   loadSequence += 1;
   loadController?.abort();
});

const { sync } = useListQuery(
   offset,
   limit,
   () => ({ kind: kindFilter.value, deal: dealFilter.value }),
   (query) => {
      kindFilter.value = (query.kind as ActivityKind) || null;
      dealFilter.value = (query.deal as string) || null;
   },
   load
);

function resetFilters() {
   kindFilter.value = null;
   dealFilter.value = null;
   applyFilters();
}

function applyFilters() {
   offset.value = 0;
   sync();
}

function prev() {
   offset.value = Math.max(0, offset.value - limit);
   sync();
}

function next() {
   if (offset.value + limit < total.value) {
      offset.value += limit;
      sync();
   }
}

async function addActivity() {
   const submittedDescription = newDescription.value;
   const submittedDealId = newDealId.value;
   const description = newDescription.value.trim();
   if (!description) {
      error.value = 'Опишите взаимодействие.';
      return;
   }
   error.value = '';
   saving.value = true;
   const payload: ActivityPayload = {
      kind: newKind.value,
      description,
      deal_id: newDealId.value,
      company_id: null,
      contact_id: null,
      lead_id: null,
   };
   try {
      await api.post('/activities', payload);
      if (newDescription.value === submittedDescription)
         newDescription.value = '';
      if (newDealId.value === submittedDealId) newDealId.value = null;
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function remove(activity: Activity) {
   if (
      !(await confirmAction(`Удалить активность «${activity.description}»?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
   try {
      await api.delete(`/activities/${activity.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}

function entityLabel(activity: Activity): string {
   return (
      activity.deal_title ??
      activity.company_name ??
      activity.contact_name ??
      activity.lead_title ??
      'Без привязки'
   );
}

function formatDateTime(iso: string): string {
   return new Date(iso).toLocaleString('ru-RU', {
      dateStyle: 'short',
      timeStyle: 'short',
   });
}
</script>

<template>
   <section class="activities">
      <header class="activities__header">
         <h1 class="activities__title">Активности</h1>
      </header>
      <form class="activities__create" @submit.prevent="addActivity">
         <CustomSelect
            v-model="newKind"
            accessible-label="Тип активности"
            :options="ACTIVITY_KIND_OPTIONS"
            option-label="label"
            option-value="value"
            class="activities__kind"
         />
         <Textarea
            v-model="newDescription"
            aria-label="Описание активности"
            placeholder="Что произошло: звонок, встреча, письмо…"
            rows="2"
            fluid
         />
         <EntitySelect
            v-model="newDealId"
            endpoint="/deals"
            label-field="title"
            sort-by="created_at"
            accessible-label="Связанная сделка"
            placeholder="Сделка (необязательно)"
            show-clear
            class="activities__deal"
         />
         <button
            class="button button--primary"
            type="submit"
            :disabled="saving"
            :aria-busy="saving"
         >
            <span>Зафиксировать</span>
            <i
               v-if="saving"
               class="pi pi-spin pi-spinner"
               aria-hidden="true"
            ></i>
         </button>
      </form>
      <p v-if="error" role="alert" class="activities__error">{{ error }}</p>
      <button
         class="button button--primary"
         v-if="error"
         type="button"
         @click="load"
      >
         <span>Повторить загрузку</span>
      </button>
      <p v-if="error && items.length" role="status">
         Показаны предыдущие результаты.
      </p>
      <form class="activities__filters" @submit.prevent="applyFilters">
         <CustomSelect
            v-model="kindFilter"
            accessible-label="Фильтр активностей по типу"
            :options="ACTIVITY_KIND_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все типы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <EntitySelect
            v-model="dealFilter"
            endpoint="/deals"
            label-field="title"
            sort-by="created_at"
            accessible-label="Фильтр активностей по сделке"
            placeholder="Все сделки"
            show-clear
            @update:model-value="applyFilters"
         />
         <button class="button button--primary" type="submit">
            <span>Применить</span>
         </button>
      </form>
      <SavedListViews resource="activities" class="activities__views" />
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <ul class="activities__feed">
            <li
               v-for="activity in items"
               :key="activity.id"
               class="activities__item"
            >
               <span
                  class="activities__badge"
                  :class="`activities__badge--${activity.kind}`"
               >
                  {{ ACTIVITY_KIND_LABELS[activity.kind] }}
               </span>
               <div class="activities__body">
                  <p class="activities__text">{{ activity.description }}</p>
                  <p class="activities__meta">
                     {{ formatDateTime(activity.happened_at) }} ·
                     {{ entityLabel(activity) }}
                     <template v-if="activity.author_name">
                        · {{ activity.author_name }}</template
                     >
                  </p>
               </div>
               <div class="activities__actions">
                  <button
                     class="button button--primary"
                     type="button"
                     :aria-label="`Удалить активность ${activity.description}`"
                     @click="remove(activity)"
                  >
                     <span>Удалить</span>
                  </button>
               </div>
            </li>
            <li
               v-if="!items.length && !loading && !error"
               class="activities__empty workspace__empty"
               role="status"
            >
               <template v-if="hasAppliedFilters">
                  <span
                     >Активности не найдены. Измените условия или сбросьте
                     фильтры.</span
                  >
                  <button
                     type="button"
                     class="button button--primary workspace__empty-action"
                     @click="resetFilters"
                  >
                     <span>Сбросить фильтры</span>
                  </button>
               </template>
               <span v-else
                  >Активностей пока нет. Зафиксируйте первое взаимодействие в
                  форме выше.</span
               >
            </li>
         </ul>
         <ContentPreloader
            :loading="loading"
            overlay
            :label="
               items.length ? 'Обновляем данные…' : 'Загрузка активностей…'
            "
         />
      </div>
      <footer class="activities__pagination">
         <button
            class="button button--primary"
            type="button"
            :disabled="loading || offset === 0"
            @click="prev"
         >
            <span>Назад</span>
         </button>
         <span>
            {{ total ? offset + 1 : 0 }}–{{
               Math.min(offset + limit, total)
            }}
            из {{ total }}
         </span>
         <button
            class="button button--primary"
            type="button"
            :disabled="loading || offset + limit >= total"
            @click="next"
         >
            <span>Вперёд</span>
         </button>
      </footer>
   </section>
</template>
