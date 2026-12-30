import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import axios from 'axios';

import { api, extractApiError } from '@/core/api';
import {
   documentToDraft,
   emptyStockDraft,
   stockDraftCommand,
} from '@/modules/warehouse/stockDocuments';
import { isStockUuid } from '@/modules/warehouse/stockPresentation';
import type { StockDocument, StockDraftKind } from '@/modules/warehouse/types';
import { useAuthStore } from '@/stores/auth';
import type { StockDocumentSource } from '../stockDocumentSource';

export function useStockDraft(
   documentId: () => string,
   initialKind: () => StockDraftKind = () => 'receipt',
   source: () => StockDocumentSource | null = () => null
) {
   const auth = useAuthStore();
   const draft = ref(emptyStockDraft());
   const document = shallowRef<StockDocument | null>(null);
   const loading = shallowRef(false);
   const saving = shallowRef(false);
   const ready = shallowRef(false);
   const errors = shallowRef<string[]>([]);
   const success = shallowRef('');
   const conflict = shallowRef(false);
   const uncertain = shallowRef(false);
   const baseline = shallowRef(JSON.stringify(draft.value));
   const dirty = computed(() => JSON.stringify(draft.value) !== baseline.value);
   const readonly = computed(
      () => document.value !== null && document.value.status !== 'draft'
   );
   let readRequest: AbortController | undefined;
   let saveRequest: AbortController | undefined;

   function accept(data: StockDocument) {
      document.value = data;
      draft.value = documentToDraft(data);
      baseline.value = JSON.stringify(draft.value);
   }

   async function load() {
      readRequest?.abort();
      saveRequest?.abort();
      document.value = null;
      draft.value = emptyStockDraft();
      if (!documentId()) draft.value.kind = initialKind();
      baseline.value = JSON.stringify(draft.value);
      ready.value = false;
      errors.value = [];
      success.value = '';
      conflict.value = false;
      uncertain.value = false;
      saving.value = false;
      loading.value = false;
      const tenantId = auth.tenantId;
      const id = documentId();
      if (!tenantId) return;
      if (!id) {
         ready.value = true;
         return;
      }
      if (!isStockUuid(id)) {
         errors.value = ['Некорректная ссылка на документ.'];
         return;
      }
      const request = new AbortController();
      readRequest = request;
      loading.value = true;
      try {
         const { data } = await api.get<StockDocument>(
            `/warehouse/documents/${id}`,
            {
               signal: request.signal,
               headers: { 'X-Tenant-ID': tenantId },
            }
         );
         if (request.signal.aborted) return;
         accept(data);
         ready.value = true;
      } catch (failure) {
         if (!request.signal.aborted) errors.value = [extractApiError(failure)];
      } finally {
         if (readRequest === request) loading.value = false;
      }
   }

   async function save(): Promise<StockDocument | null> {
      if (
         !ready.value ||
         loading.value ||
         saving.value ||
         readonly.value ||
         conflict.value ||
         uncertain.value
      )
         return null;
      const tenantId = auth.tenantId;
      if (!tenantId) return null;
      const command = stockDraftCommand(draft.value, document.value);
      errors.value = command.errors;
      success.value = '';
      if (command.errors.length) return null;
      const id = documentId();
      const request = new AbortController();
      saveRequest = request;
      saving.value = true;
      try {
         const config = {
            signal: request.signal,
            headers: { 'X-Tenant-ID': tenantId },
         };
         const { data } = id
            ? await api.put<StockDocument>(
                 `/warehouse/documents/${id}`,
                 command.payload,
                 config
              )
            : await api.post<StockDocument>(
                 source()
                    ? '/warehouse/documents/from-crm'
                    : '/warehouse/documents',
                 {
                    ...command.payload,
                    ...(source() ? { source: { ...source()! } } : {}),
                 },
                 config
              );
         if (request.signal.aborted) return null;
         accept(data);
         success.value = 'Черновик сохранён. Остатки не изменены.';
         return data;
      } catch (failure) {
         if (request.signal.aborted) return null;
         const response = axios.isAxiosError(failure)
            ? failure.response
            : undefined;
         const error = response?.data?.error as
            | { code?: string; details?: { field: string; message: string }[] }
            | undefined;
         conflict.value = error?.code === 'stock_version_conflict';
         uncertain.value = !id && (!response || response.status >= 500);
         errors.value = [extractApiError(failure)];
         if (error?.details)
            errors.value.push(
               ...error.details.map((item) => `${item.field}: ${item.message}`)
            );
         if (conflict.value)
            errors.value.push(
               'Состояние документа изменилось. Ваши правки сохранены в форме; загрузите актуальную версию перед повторным редактированием.'
            );
         if (uncertain.value)
            errors.value.push(
               'Результат создания неизвестен. Проверьте список документов перед повторной отправкой, чтобы не создать дубликат.'
            );
         return null;
      } finally {
         if (saveRequest === request) saving.value = false;
      }
   }

   watch(
      () => [
         auth.tenantId,
         documentId(),
         documentId() ? null : initialKind(),
         documentId() ? null : source(),
      ],
      () => {
         void load();
      },
      { immediate: true, flush: 'sync' }
   );
   onBeforeUnmount(() => {
      readRequest?.abort();
      saveRequest?.abort();
   });
   return {
      draft,
      document,
      loading,
      saving,
      ready,
      errors,
      success,
      conflict,
      uncertain,
      dirty,
      readonly,
      load,
      save,
   };
}
