<script setup lang="ts">
import { computed, onMounted, onUnmounted, shallowRef } from 'vue';
import DataTable from '@/components/DataTable.vue';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import {
   useEntityActivities,
   type ActivityEntity,
} from '@/modules/activities/useEntityActivities';
import { ACTIVITY_KIND_LABELS } from '@/modules/activities/types';
import '@/scss/components/entity-activities.scss';

const props = defineProps<{ entityType: ActivityEntity; entityId?: string }>();
const access = useProductAccessStore();
const canView = computed(() => access.hasPermission('crm', 'activity.view'));
const {
   rows,
   total,
   page,
   limit,
   loading,
   error,
   forbidden,
   storageKey,
   sortField,
   sortDirection,
   load,
   sort,
   next,
   previous,
} = useEntityActivities(() => ({
   type: props.entityType,
   id: props.entityId,
   enabled: canView.value,
}));
const settingsOpen = shallowRef(false);
const columns = [
   { key: 'happened_at', label: 'Дата и время', sortable: true, locked: true },
   { key: 'kind', label: 'Вид', sortable: true },
   { key: 'description', label: 'Содержание' },
   { key: 'author_name', label: 'Автор', sortable: true },
];
function visible() {
   if (document.visibilityState === 'visible') void load();
}
onMounted(() => document.addEventListener('visibilitychange', visible));
onUnmounted(() => document.removeEventListener('visibilitychange', visible));
</script>

<template>
   <section
      v-if="canView"
      class="entity-activities"
      aria-label="Активности объекта"
   >
      <header class="entity-activities__header">
         <div>
            <h2>Активности</h2>
            <p>История взаимодействий и завершения связанных задач.</p>
         </div>
         <button type="button" class="button" :disabled="loading" @click="load">
            Обновить активности
         </button>
         <button type="button" class="button" @click="settingsOpen = true">
            Настроить список активностей
         </button>
      </header>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="!forbidden">
         <div class="entity-activities__table">
            <DataTable
               v-model:settings-open="settingsOpen"
               :rows="rows"
               :columns="columns"
               :row-key="(row) => row.id"
               :storage-key="storageKey"
               settings-title="Активности объекта"
               table-label="Активности объекта"
               :loading="loading"
               :empty="!rows.length"
               :sort-field="sortField"
               :sort-direction="sortDirection"
               @sort="sort"
            >
               <template #cell-happened_at="{ row }">{{
                  new Date(row.happened_at).toLocaleString('ru-RU')
               }}</template>
               <template #cell-kind="{ row }">{{
                  ACTIVITY_KIND_LABELS[row.kind]
               }}</template>
               <template #cell-description="{ row }">{{
                  row.description
               }}</template>
               <template #cell-author_name="{ row }">{{
                  row.author_name ??
                  (row.author_id ? 'Пользователь' : 'Система')
               }}</template>
               <template #empty>Активностей пока нет.</template>
            </DataTable>
         </div>
         <footer class="entity-activities__pagination">
            <span>Всего: {{ total }}</span>
            <button
               type="button"
               class="button"
               :disabled="loading || page <= 1"
               @click="previous"
            >
               Предыдущая
            </button>
            <span
               >Страница {{ page }} из
               {{ Math.max(1, Math.ceil(total / limit)) }}</span
            >
            <button
               type="button"
               class="button"
               :disabled="loading || page * limit >= total"
               @click="next"
            >
               Следующая
            </button>
         </footer>
      </template>
   </section>
</template>
