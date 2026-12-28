<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import ListPagination from '@/core/ListPagination.vue';
import { useListQuery } from '@/core/useListQuery';
import type { Contact, ContactList } from '@/modules/contacts/types';

const router = useRouter();
const items = ref<Contact[]>([]);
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
      const { data } = await api.get<ContactList>('/contacts', {
         params: {
            limit,
            offset: offset.value,
            search: search.value || undefined,
            sort_by: 'full_name',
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

const { sync } = useListQuery(offset, limit, () => ({ search: search.value }), (query) => { search.value = query.search ?? ''; }, load);

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   void load();
}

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
   if (!await confirmAction(`Удалить контакт «${contact.full_name}»?`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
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
         <button class="button button--primary" type="button" @click="toggleArchived">{{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}</button>
         <button class="button button--primary" type="button" @click="router.push({ name: 'contact-create' })"><span>Создать контакт</span></button>
      </header>
      <form class="contacts__search" @submit.prevent="applySearch">
         <InputText v-model="search" aria-label="Поиск контактов по имени" placeholder="Поиск по имени" fluid />
         <button class="button button--primary" type="submit"><span>Найти</span></button>
      </form>
      <p v-if="error" role="alert" class="contacts__error">{{ error }}</p>
      <button class="button button--primary" v-if="error" type="button" @click="load"><span>Повторить загрузку</span></button>
      <p v-if="error && items.length" role="status">Показаны предыдущие результаты.</p>
      <div
         class="workspace__data"
         :class="{ 'workspace__data--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица контактов, прокрутка по горизонтали"
            tabindex="0"
         >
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
                        <small v-if="contact.archived_at">В архиве</small>
                        </RouterLink>
                     </td>
                     <td>{{ contact.position ?? '—' }}</td>
                     <td>{{ contact.phone ?? '—' }}</td>
                     <td>{{ contact.email ?? '—' }}</td>
                     <td>{{ contact.companies.map((link) => link.company_name).join(', ') || '—' }}</td>
                     <td>
                        <div class="contacts__actions">
                           <button class="button button--primary" type="button" :aria-label="`Удалить контакт ${contact.full_name}`" @click="remove(contact)"><span>Удалить</span></button>
                        </div>
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading && !error">
                     <td colspan="6">
                        <div class="workspace__empty" role="status">
                           <template v-if="hasAppliedFilters">
                              <span>Контакты не найдены. Измените условия или сбросьте фильтры.</span>
                              <button type="button" class="button button--primary workspace__empty-action" @click="resetFilters"><span>Сбросить фильтры</span></button>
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
         <ContentPreloader
            :loading="loading"
            overlay
            :label="items.length ? 'Обновляем данные…' : 'Загрузка контактов…'"
         />
      </div>
      <ListPagination
         class="contacts__pagination"
         :offset="offset"
         :limit="limit"
         :total="total"
         :loading="loading"
         @prev="prev"
         @next="next"
      />
   </section>
</template>
