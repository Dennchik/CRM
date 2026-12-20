<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { useListQuery } from '@/core/useListQuery';
import type { Contact, ContactList } from '@/modules/contacts/types';

const router = useRouter();
const items = ref<Contact[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const search = ref('');
const error = ref('');
const loading = ref(false);
const hasAppliedFilters = ref(false);

let loadSequence = 0;
async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(search.value);
   error.value = '';
   try {
      const { data } = await api.get<ContactList>('/contacts', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            sort_by: 'full_name',
            order: 'asc',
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

const { sync } = useListQuery(offset, limit, () => ({ search: search.value }), (query) => { search.value = query.search ?? ''; }, load);

function resetFilters() {
   search.value = "";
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

async function remove(contact: Contact) {
   if (!window.confirm(`Удалить контакт «${contact.full_name}»?`)) return;
   try {
      await api.delete(`/contacts/${contact.id}`);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}
</script>

<template>
   <section class="contacts">
      <header class="contacts__header">
         <h1 class="contacts__title">Контакты</h1>
         <Button label="Создать контакт" @click="router.push({ name: 'contact-create' })" />
      </header>
      <form class="contacts__search" @submit.prevent="applySearch">
         <InputText v-model="search" aria-label="Поиск контактов по имени" placeholder="Поиск по имени" fluid />
         <Button type="submit" label="Найти" severity="secondary" />
      </form>
      <p v-if="error" role="alert" class="contacts__error">{{ error }}</p>
      <Button v-if="error" type="button" label="Повторить загрузку" @click="load" />
      <p v-if="loading" role="status">Загрузка… <span v-if="items.length">Пока показаны предыдущие результаты.</span></p>
      <p v-else-if="error && items.length">Показаны предыдущие результаты.</p>
      <div class="workspace__table-scroll" role="region" aria-label="Таблица контактов, прокрутка по горизонтали" tabindex="0">
         <table class="contacts__table">
            <thead>
               <tr>
                  <th>Имя</th>
                  <th>Должность</th>
                  <th>Телефон</th>
                  <th>Email</th>
                  <th>Компании</th>
                  <th>Действия</th>
               </tr>
            </thead>
            <tbody>
               <tr v-for="contact in items" :key="contact.id">
                  <td>
                     <RouterLink
                        class="contacts__link"
                        :to="{ name: 'contact-edit', params: { id: contact.id } }"
                     >
                        {{ contact.full_name }}
                     </RouterLink>
                  </td>
                  <td>{{ contact.position ?? '—' }}</td>
                  <td>{{ contact.phone ?? '—' }}</td>
                  <td>{{ contact.email ?? '—' }}</td>
                  <td>{{ contact.companies.map((link) => link.company_name).join(', ') || '—' }}</td>
                  <td>
                     <div class="contacts__actions">
                        <Button
                           label="Удалить"
                           :aria-label="`Удалить контакт ${contact.full_name}`"
                           severity="danger"
                           text
                           @click="remove(contact)"
                        />
                     </div>
                  </td>
               </tr>
               <tr v-if="!items.length && !loading && !error">
                  <td colspan="6">
                     <div class="workspace__empty" role="status">
                        <template v-if="hasAppliedFilters">
                           <span>Контакты не найдены. Измените условия или сбросьте фильтры.</span>
                           <button type="button" class="workspace__empty-action" @click="resetFilters">Сбросить фильтры</button>
                        </template>
                        <template v-else>
                           <span>Контактов пока нет.</span>
                           <RouterLink class="workspace__empty-action" :to="{ name: 'contact-create' }">Создать контакт</RouterLink>
                        </template>
                     </div>
                  </td>
               </tr>
            </tbody>
         </table>
      </div>
      <footer class="contacts__pagination">
         <Button label="Назад" severity="secondary" text :disabled="loading || offset === 0" @click="prev" />
         <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
         <Button
            label="Вперёд"
            severity="secondary"
            text
            :disabled="loading || offset + limit >= total"
            @click="next"
         />
      </footer>
   </section>
</template>
