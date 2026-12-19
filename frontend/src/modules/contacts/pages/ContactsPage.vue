<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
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
const confirmId = ref<string | null>(null);

async function load() {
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

async function remove(contact: Contact) {
   if (confirmId.value !== contact.id) {
      confirmId.value = contact.id;
      return;
   }
   confirmId.value = null;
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
      <p v-if="error" class="contacts__error">{{ error }}</p>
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
                           :label="confirmId === contact.id ? 'Подтвердить' : 'Удалить'"
                           severity="danger"
                           text
                           @click="remove(contact)"
                        />
                        <span v-if="confirmId === contact.id" class="contacts__confirm">
                           Точно удалить?
                        </span>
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
