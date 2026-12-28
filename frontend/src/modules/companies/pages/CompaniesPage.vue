<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ListPagination from '@/core/ListPagination.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Company, CompanyList } from '@/modules/companies/types';

const router = useRouter();
const items = ref<Company[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const includeArchived = ref(false);
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(search.value || includeArchived.value);
   error.value = '';
   try {
      const { data } = await api.get<CompanyList>('/companies', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            sort_by: 'name',
            order: 'asc',
            include_archived: includeArchived.value,
         },
      });
      if (request !== loadSequence) return;
      items.value = data.items;
      hasAppliedFilters.value = filtered;
      total.value = data.total;
   } catch (e) {
      if (request === loadSequence) error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

const { sync } = useListQuery(
   offset,
   limit,
   () => ({ search: search.value }),
   (query) => {
      search.value = query.search ?? '';
   },
   load
);

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   void load();
}

function resetFilters() {
   search.value = '';
   applySearch();
}

function applySearch() {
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

async function remove(company: Company) {
   if (!await confirmAction(`Удалить компанию «${company.name}»?`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
   try {
      await api.delete(`/companies/${company.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="companies">
      <header class="companies__header">
         <h1 class="companies__title">Компании</h1>
         <button class="button button--primary" type="button" @click="toggleArchived">{{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}</button>
         <button
            class="button button--primary"
            type="button"
            @click="router.push({ name: 'company-create' })"
         >
            <span>Создать компанию</span>
         </button>
      </header>
      <form class="companies__search" @submit.prevent="applySearch">
         <InputText
            v-model="search"
            aria-label="Поиск компаний по названию"
            placeholder="Поиск по названию"
            fluid
         />
         <button class="button button--primary" type="submit">
            <span>Найти</span>
         </button>
      </form>
      <p v-if="error" role="alert" class="companies__error">{{ error }}</p>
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
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица компаний, прокрутка по горизонтали"
            tabindex="0"
         >
            <table class="companies__table">
               <thead>
                  <tr>
                     <th>Название</th>
                     <th>Телефон</th>
                     <th>Email</th>
                     <th>Обновлена</th>
                     <th>Действия</th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="company in items" :key="company.id">
                     <td>
                        <RouterLink
                           class="companies__link"
                           :to="{
                              name: 'company-edit',
                              params: { id: company.id },
                           }"
                        >
                           {{ company.name }}
                        <small v-if="company.archived_at">В архиве</small>
                        </RouterLink>
                     </td>
                     <td>{{ company.phone ?? '—' }}</td>
                     <td>{{ company.email ?? '—' }}</td>
                     <td>
                        {{
                           new Date(company.updated_at).toLocaleDateString('ru-RU')
                        }}
                     </td>
                     <td>
                        <div class="companies__actions">
                           <button
                              class="button button--primary"
                              type="button"
                              :aria-label="`Удалить компанию ${company.name}`"
                              @click="remove(company)"
                           >
                              <span>Удалить</span>
                           </button>
                        </div>
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading && !error">
                     <td colspan="5">
                        <div class="workspace__empty" role="status">
                           <template v-if="hasAppliedFilters">
                              <span
                                 >Компании не найдены. Измените условия или
                                 сбросьте фильтры.</span
                              >
                              <button
                                 type="button"
                                 class="button button--primary"
                                 @click="resetFilters"
                              >
                                 <span>Сбросить фильтры</span>
                              </button>
                           </template>
                           <template v-else>
                              <span>Компаний пока нет.</span>
                              <RouterLink
                                 class="workspace__empty-action"
                                 :to="{ name: 'company-create' }"
                                 >Создать компанию</RouterLink
                              >
                           </template>
                        </div>
                     </td>
                  </tr>
               </tbody>
            </table>
         </div>
         <ContentPreloader
            :loading="loading"
            overlay
            :label="items.length ? 'Обновляем данные…' : 'Загрузка компаний…'"
         />
      </div>
      <ListPagination
         class="companies__pagination"
         :offset="offset"
         :limit="limit"
         :total="total"
         :loading="loading"
         @prev="prev"
         @next="next"
      />
   </section>
</template>
