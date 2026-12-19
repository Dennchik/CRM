<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import type { Company, CompanyList } from '@/modules/companies/types';

const router = useRouter();
const items = ref<Company[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);
const confirmId = ref<string | null>(null);

async function load() {
   loading.value = true;
   const filtered = Boolean(search.value);
   error.value = '';
   try {
      const { data } = await api.get<CompanyList>('/companies', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            sort_by: 'name',
            order: 'asc',
         },
      });
      items.value = data.items;
      hasAppliedFilters.value = filtered;
      total.value = data.total;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

onMounted(load);

function resetFilters() {
   search.value = "";
   applySearch();
}

function applySearch() {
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

async function remove(company: Company) {
   if (confirmId.value !== company.id) {
      confirmId.value = company.id;
      return;
   }
   confirmId.value = null;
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
         <Button label="Создать компанию" @click="router.push({ name: 'company-create' })" />
      </header>
      <form class="companies__search" @submit.prevent="applySearch">
         <InputText v-model="search" aria-label="Поиск компаний по названию" placeholder="Поиск по названию" fluid />
         <Button type="submit" label="Найти" severity="secondary" />
      </form>
      <p v-if="error" class="companies__error">{{ error }}</p>
      <div class="workspace__table-scroll" role="region" aria-label="Таблица компаний, прокрутка по горизонтали" tabindex="0">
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
                        :to="{ name: 'company-edit', params: { id: company.id } }"
                     >
                        {{ company.name }}
                     </RouterLink>
                  </td>
                  <td>{{ company.phone ?? '—' }}</td>
                  <td>{{ company.email ?? '—' }}</td>
                  <td>{{ new Date(company.updated_at).toLocaleDateString('ru-RU') }}</td>
                  <td>
                     <div class="companies__actions">
                        <Button
                           :label="confirmId === company.id ? 'Подтвердить' : 'Удалить'"
                           severity="danger"
                           text
                           @click="remove(company)"
                        />
                        <span v-if="confirmId === company.id" class="companies__confirm">
                           Точно удалить?
                        </span>
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="5">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Компании не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
                        </template>
                        <template v-else>
                           <span>Компаний пока нет.</span>
                           <RouterLink class="workspace__empty-action" :to="{ name: 'company-create' }">Создать компанию</RouterLink>
                        </template>
                     </div>
                  </td>
               </tr>
            </tbody>
         </table>
      </div>
      <footer class="companies__pagination">
         <Button label="Назад" severity="secondary" text :disabled="offset === 0" @click="prev" />
         <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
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
