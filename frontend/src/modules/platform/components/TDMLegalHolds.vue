<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import { api, extractApiError } from '@/core/api';
import TdmDisclosure from './TdmDisclosure.vue';
import { useTdmRegistryList } from '../composables/useTdmRegistryList';
import {
   formatTdmDate,
   isTdmUuid,
   type LegalHold,
} from '../types/tdmGovernance';

const props = defineProps<{ tenantId: string }>();
const emit = defineEmits<{ changed: [] }>();
const { items, loading, error, hasMore, load, loadMore } =
   useTdmRegistryList<LegalHold>(() => props.tenantId, 'legal-holds');
const reference = ref('');
const reason = ref('');
const busy = ref(false);
const success = ref('');
const canAct = computed(
   () => isTdmUuid(props.tenantId) && reason.value.trim().length >= 8
);
watch(
   () => props.tenantId,
   () => {
      success.value = '';
      reference.value = '';
      reason.value = '';
   }
);

async function save(hold?: LegalHold) {
   if (
      !canAct.value ||
      busy.value ||
      (!hold && reference.value.trim().length < 8)
   )
      return;
   const target = props.tenantId;
   busy.value = true;
   error.value = '';
   success.value = '';
   try {
      const base = `/platform/tdm/tenants/${target}/legal-holds`;
      if (hold) {
         await api.post(`${base}/${hold.id}/release`, {
            reason: reason.value.trim(),
         });
      } else {
         await api.post(
            base,
            { reference: reference.value.trim(), reason: reason.value.trim() },
            {
               headers: { 'Idempotency-Key': crypto.randomUUID() },
            }
         );
      }
      if (target === props.tenantId) {
         success.value = hold
            ? 'Запрет снят. История сохранена.'
            : 'Запрет физического удаления установлен.';
         emit('changed');
         await load();
      }
   } catch (failure) {
      if (target === props.tenantId) error.value = extractApiError(failure);
   } finally {
      busy.value = false;
   }
}
</script>

<template>
   <section class="tdm-admin__panel" aria-labelledby="tdm-legal-holds-title">
      <div class="tdm-admin__panel-heading">
         <div>
            <h2 id="tdm-legal-holds-title">Запреты удаления</h2>
            <p>
               Защищают базу выбранной организации от физического удаления.
               Запрет действует, пока оператор явно не снимет его с указанием
               причины.
            </p>
         </div>
         <button
            type="button"
            class="button tdm-admin__button tdm-admin__button--secondary"
            :disabled="loading || !isTdmUuid(tenantId)"
            @click="load"
         >
            <span>Обновить запреты</span>
         </button>
      </div>
      <p v-if="!isTdmUuid(tenantId)">Выберите организацию в начале страницы.</p>
      <template v-else>
         <p v-if="error" role="alert">{{ error }}</p>
         <p v-if="success" role="status">{{ success }}</p>
         <div class="tdm-admin__form-grid">
            <label class="tdm-admin__field">
               <span>Номер основания для нового запрета</span>
               <input
                  v-model="reference"
                  type="text"
                  minlength="8"
                  maxlength="160"
                  :disabled="busy"
               />
            </label>
            <label class="tdm-admin__field">
               <span>Причина установки или снятия — минимум 8 символов</span>
               <input
                  v-model="reason"
                  type="text"
                  minlength="8"
                  maxlength="1000"
                  :disabled="busy"
               />
            </label>
         </div>
         <button
            type="button"
            class="button button--primary"
            :disabled="busy || !canAct || reference.trim().length < 8"
            @click="save()"
         >
            <span>Установить запрет</span>
         </button>
         <p v-if="loading" role="status">Загрузка запретов…</p>
         <p v-else-if="!items.length">Запреты не зарегистрированы.</p>
         <div
            v-for="hold in items"
            :key="hold.id"
            class="tdm-admin__governance-record"
         >
            <strong
               >{{ hold.reference }} —
               {{ hold.released_at ? 'снят' : 'действует' }}</strong
            >
            <p>{{ hold.reason }}</p>
            <p>Установлен {{ formatTdmDate(hold.created_at) }}</p>
            <p v-if="hold.released_at">
               Снят {{ formatTdmDate(hold.released_at) }} ·
               {{ hold.release_reason }}
            </p>
            <TdmDisclosure title="Кто изменял запрет"
               ><p>Установил оператор: {{ hold.created_by }}</p>
               <p v-if="hold.released_by">
                  Снял оператор: {{ hold.released_by }}
               </p></TdmDisclosure
            >
            <button
               v-if="!hold.released_at"
               type="button"
               class="button tdm-admin__button tdm-admin__button--secondary"
               :disabled="busy || !canAct"
               @click="save(hold)"
            >
               <span>Снять запрет с указанной причиной</span>
            </button>
         </div>
         <button
            v-if="hasMore"
            type="button"
            class="button tdm-admin__button tdm-admin__button--secondary"
            :disabled="loading"
            @click="loadMore"
         >
            <span>Показать ещё запреты</span>
         </button>
      </template>
   </section>
</template>
