<script setup lang="ts">
import { computed, onScopeDispose, shallowRef, watch } from 'vue';
import CustomSelect from '@/core/CustomSelect.vue';
import { isAxiosError } from 'axios';
import { confirmAction } from '@/core/confirmation';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { AutomationProfile } from '@/modules/platform/automationDesigner';
import TaskActivityAutomation from './TaskActivityAutomation.vue';
const props = defineProps<{ profile: AutomationProfile }>();
const auth = useAuthStore();
const rows = shallowRef<{ id: string; name: string; enabled: boolean }[]>([]),
   selected = shallowRef(''),
   name = shallowRef(''),
   error = shallowRef(''),
   busy = shallowRef(false);
const dirty = shallowRef(false),
   working = shallowRef(false);
async function selectRule(value: string | number | null) {
   if (working.value) return;
   const originalScope = identity.value;
   if (
      dirty.value &&
      !(await confirmAction('Отменить несохранённые изменения правила?', {
         confirmLabel: 'Переключить правило',
      }))
   )
      return;
   if (originalScope !== identity.value) return;
   selected.value = String(value ?? '');
   dirty.value = false;
}
const identity = computed(() =>
   auth.token &&
   auth.currentMembership?.is_active &&
   ['owner', 'admin'].includes(auth.currentMembership.role_code)
      ? `${auth.user?.id}:${auth.tenantId}:${auth.currentMembership.role_code}`
      : ''
);
const options = computed(() => [
   { value: '', label: 'Исходное правило' },
   ...rows.value.map((row) => ({
      value: row.id,
      label: row.name + (row.enabled ? ' · Включено' : ' · Выключено'),
   })),
]);
const current = computed(() =>
   selected.value
      ? {
           ...props.profile,
           path: `${props.profile.path}/rules/${selected.value}`,
        }
      : props.profile
);
let request: AbortController | undefined;
async function load() {
   request?.abort();
   if (!identity.value) return;
   const controller = new AbortController(),
      scope = identity.value;
   request = controller;
   busy.value = true;
   error.value = '';
   try {
      const { data } = await api.get<{ items: typeof rows.value }>(
         `${props.profile.path}/rules`,
         {
            headers: { 'X-Tenant-ID': auth.tenantId },
            signal: controller.signal,
         }
      );
      if (!controller.signal.aborted && scope === identity.value)
         rows.value = data.items;
   } catch (failure) {
      if (!controller.signal.aborted && scope === identity.value) {
         error.value = extractApiError(failure);
         if (
            isAxiosError(failure) &&
            [401, 403].includes(failure.response?.status ?? 0)
         ) {
            rows.value = [];
            selected.value = '';
         }
      }
   } finally {
      if (request === controller) busy.value = false;
   }
}
async function create() {
   if (busy.value || working.value || !identity.value || !name.value.trim())
      return;
   const originalScope = identity.value;
   if (
      dirty.value &&
      !(await confirmAction(
         'Создать новое правило и отменить несохранённые изменения текущего?',
         { confirmLabel: 'Создать правило' }
      ))
   )
      return;
   if (originalScope !== identity.value) return;
   const scope = identity.value,
      controller = new AbortController();
   request = controller;
   busy.value = true;
   error.value = '';
   try {
      const { data } = await api.post<{ id: string }>(
         `${props.profile.path}/rules`,
         { name: name.value.trim() },
         {
            headers: { 'X-Tenant-ID': auth.tenantId },
            signal: controller.signal,
         }
      );
      if (!controller.signal.aborted && scope === identity.value) {
         name.value = '';
         await load();
         if (scope === identity.value) selected.value = data.id;
      }
   } catch (failure) {
      if (!controller.signal.aborted && scope === identity.value)
         error.value = extractApiError(failure);
   } finally {
      if (request === controller) busy.value = false;
   }
}
watch(
   identity,
   () => {
      request?.abort();
      rows.value = [];
      selected.value = '';
      name.value = '';
      error.value = '';
      busy.value = false;
      void load();
   },
   { immediate: true, flush: 'sync' }
);
onScopeDispose(() => request?.abort());
</script>
<template>
   <section class="automation automation-designer" data-automation-rules>
      <header class="automation-designer__header">
         <h2>{{ profile.title }} — правила</h2>
         <button
            type="button"
            class="button"
            :disabled="busy || working"
            @click="load"
         >
            <span>Обновить список правил</span>
         </button>
      </header>
      <p>
         Каждое включённое правило выполняется независимо. Если совпадут
         несколько правил, каждое создаст свои активности. Новые правила
         выключены; ненужное правило можно отключить с сохранением истории.
      </p>
      <p v-if="error" role="alert" class="automation-designer__error">
         {{ error }}
      </p>
      <label class="automation-designer__field"
         >Правило<CustomSelect
            :model-value="selected"
            @update:model-value="selectRule"
            :options="options"
            :disabled="busy || working"
            accessible-label="Выбрать правило автоматизации"
      /></label>
      <form class="automation-designer__actions" @submit.prevent="create">
         <label class="automation-designer__field"
            >Название нового правила<input
               v-model="name"
               maxlength="80"
               :disabled="busy || working" /></label
         ><button
            type="submit"
            class="button"
            :disabled="busy || working || !name.trim() || rows.length >= 20"
         >
            <span>Создать правило</span>
         </button>
      </form>
      <TaskActivityAutomation
         v-if="identity"
         :key="current.path + identity"
         :profile="current"
         @changed="load"
         @dirty="dirty = $event"
         @working="working = $event"
      />
   </section>
</template>
