<script setup lang="ts">
import { onMounted, ref } from 'vue';
import Button from 'primevue/button';
import Select from 'primevue/select';
import Textarea from 'primevue/textarea';

import { api, extractApiError } from '@/core/api';
import type {
   Activity,
   ActivityKind,
   ActivityList,
   ActivityPayload,
} from '@/modules/activities/types';
import { ACTIVITY_KIND_LABELS, ACTIVITY_KIND_OPTIONS } from '@/modules/activities/types';
import type { Deal, DealList } from '@/modules/deals/types';

const items = ref<Activity[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const deals = ref<Deal[]>([]);
const kindFilter = ref<ActivityKind | null>(null);
const dealFilter = ref<string | null>(null);
const newKind = ref<ActivityKind>('call');
const newDescription = ref('');
const newDealId = ref<string | null>(null);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);
const saving = ref(false);
const confirmId = ref<string | null>(null);

async function load() {
   loading.value = true;
   const filtered = Boolean(kindFilter.value || dealFilter.value);
   error.value = '';
   try {
      const [activitiesResponse, dealsResponse] = await Promise.all([
         api.get<ActivityList>('/activities', {
            params: {
               limit,
               offset: offset.value,
               kind: kindFilter.value || undefined,
               deal_id: dealFilter.value || undefined,
               sort_by: 'happened_at',
               order: 'desc',
            },
         }),
         api.get<DealList>('/deals', {
            params: { limit: 200, sort_by: 'created_at', order: 'desc' },
         }),
      ]);
      items.value = activitiesResponse.data.items;
      hasAppliedFilters.value = filtered;
      total.value = activitiesResponse.data.total;
      deals.value = dealsResponse.data.items;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

onMounted(load);

function resetFilters() {
   kindFilter.value = null;
   dealFilter.value = null;
   applyFilters();
}

function applyFilters() {
   offset.value = 0;
   load();
}

function prev() {
   offset.value = Math.max(0, offset.value - limit);
   load();
}

function next() {
   if (offset.value + limit < total.value) {
      offset.value += limit;
      load();
   }
}

async function addActivity() {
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
      newDescription.value = '';
      newDealId.value = null;
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

async function remove(activity: Activity) {
   if (confirmId.value !== activity.id) {
      confirmId.value = activity.id;
      return;
   }
   confirmId.value = null;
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
   return new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
}
</script>

<template>
   <section class="activities">
      <header class="activities__header">
         <h1 class="activities__title">Активности</h1>
      </header>
      <form class="activities__create" @submit.prevent="addActivity">
         <Select
            v-model="newKind"
            :options="ACTIVITY_KIND_OPTIONS"
            option-label="label"
            option-value="value"
            class="activities__kind"
         />
         <Textarea
            v-model="newDescription"
            placeholder="Что произошло: звонок, встреча, письмо…"
            rows="2"
            fluid
         />
         <Select
            v-model="newDealId"
            :options="deals"
            option-label="title"
            option-value="id"
            placeholder="Сделка (необязательно)"
            show-clear
            class="activities__deal"
         />
         <Button type="submit" label="Зафиксировать" :loading="saving" />
      </form>
      <p v-if="error" class="activities__error">{{ error }}</p>
      <form class="activities__filters" @submit.prevent="applyFilters">
         <Select
            v-model="kindFilter"
            aria-label="Фильтр активностей по типу"
            :options="ACTIVITY_KIND_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="Все типы"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Select
            v-model="dealFilter"
            aria-label="Фильтр активностей по сделке"
            :options="deals"
            option-label="title"
            option-value="id"
            placeholder="Все сделки"
            show-clear
            fluid
            @update:model-value="applyFilters"
         />
         <Button type="submit" label="Применить" severity="secondary" />
      </form>
      <ul class="activities__feed">
         <li v-for="activity in items" :key="activity.id" class="activities__item">
            <span class="activities__badge" :class="`activities__badge--${activity.kind}`">
               {{ ACTIVITY_KIND_LABELS[activity.kind] }}
            </span>
            <div class="activities__body">
               <p class="activities__text">{{ activity.description }}</p>
               <p class="activities__meta">
                  {{ formatDateTime(activity.happened_at) }} · {{ entityLabel(activity) }}
                  <template v-if="activity.author_name"> · {{ activity.author_name }}</template>
               </p>
            </div>
            <div class="activities__actions">
               <Button
                  :label="confirmId === activity.id ? 'Подтвердить' : 'Удалить'"
                  severity="danger"
                  text
                  @click="remove(activity)"
               />
            </div>
         </li>
         <li v-if="!items.length && !loading && !error" class="activities__empty workspace__empty" role="status">
            <template v-if="hasAppliedFilters">
               <span>Активности не найдены. Измените условия или сбросьте фильтры.</span>
               <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
            </template>
            <span v-else>Активностей пока нет. Зафиксируйте первое взаимодействие в форме выше.</span>
         </li>
      </ul>
      <footer class="activities__pagination">
         <Button label="Назад" severity="secondary" text :disabled="offset === 0" @click="prev" />
         <span>
            {{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}
         </span>
         <Button
            label="Вперёд"
            severity="secondary"
            text
            :disabled="offset + limit >= total"
            @click="next"
         />
      </footer>
   </section>
</template>
