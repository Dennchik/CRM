import { onBeforeUnmount, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { StockDocument } from '../types';

export type StockAction = 'post' | 'reverse' | 'cancel';
export function stockActionAllowed(
   document: StockDocument,
   action: StockAction
) {
   return action === 'post' || action === 'cancel'
      ? document.status === 'draft'
      : document.status === 'posted' && document.kind !== 'reversal';
}
export function useStockCommands() {
   const auth = useAuthStore();
   const busy = shallowRef(false);
   const succeeded = shallowRef(false);
   const messages = shallowRef<string[]>([]);
   const keys = new Map<string, string>();
   let request: AbortController | undefined;
   async function run(
      documents: StockDocument[],
      action: StockAction,
      reason: string
   ) {
      if (busy.value || !auth.tenantId || !documents.length) return false;
      succeeded.value = false;
      if (
         documents.some((document) => !stockActionAllowed(document, action)) ||
         (action !== 'post' && (!reason.trim() || reason.trim().length > 4000))
      )
         return false;
      const tenantId = auth.tenantId;
      const snapshot = documents.map((document) => ({ ...document }));
      const pending = new AbortController();
      request = pending;
      busy.value = true;
      messages.value = [];
      let completed = 0;
      try {
         for (const document of snapshot) {
            if (pending.signal.aborted || auth.tenantId !== tenantId) break;
            const signature = JSON.stringify([
               tenantId,
               document.id,
               document.version,
               action,
               action !== 'post' ? reason.trim() : '',
            ]);
            const key = keys.get(signature) ?? crypto.randomUUID();
            keys.set(signature, key);
            try {
               await api.post(
                  `/warehouse/documents/${document.id}/${action}`,
                  {
                     expected_version: document.version,
                     ...(action !== 'post' ? { reason: reason.trim() } : {}),
                  },
                  {
                     headers: {
                        'X-Tenant-ID': tenantId,
                        'Idempotency-Key': key,
                     },
                     signal: pending.signal,
                  }
               );
               if (!pending.signal.aborted && auth.tenantId === tenantId)
                  completed++;
            } catch (failure) {
               if (!pending.signal.aborted && auth.tenantId === tenantId)
                  messages.value = [
                     ...messages.value,
                     `№ ${document.number}: ${extractApiError(failure)} Проверьте актуальное состояние перед повтором.`,
                  ];
               // После неизвестного результата не отправляем остальные команды автоматически.
               break;
            }
         }
         if (!pending.signal.aborted && auth.tenantId === tenantId)
            messages.value = [
               `Выполнено: ${completed} из ${snapshot.length}.`,
               ...messages.value,
            ];
         succeeded.value =
            !pending.signal.aborted &&
            auth.tenantId === tenantId &&
            completed === snapshot.length;
         return !pending.signal.aborted && auth.tenantId === tenantId;
      } finally {
         if (request === pending) busy.value = false;
      }
   }
   watch(
      () => auth.tenantId,
      () => {
         request?.abort();
         messages.value = [];
         keys.clear();
         succeeded.value = false;
         busy.value = false;
      },
      { flush: 'sync' }
   );
   onBeforeUnmount(() => request?.abort());
   return { busy, messages, succeeded, run };
}
