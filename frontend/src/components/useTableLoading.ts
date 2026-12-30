import { onBeforeUnmount, shallowRef, watch } from 'vue';

const MINIMUM_LOADING_MS = 300;
const REVEAL_MS = 250;

// Управляет только показом строк: запросы не замедляются, ответы ожидают завершения прелоадера.
export function useTableLoading<T>(
   rows: () => readonly T[],
   loading: () => boolean | undefined,
   context: () => string
) {
   const displayedRows = shallowRef<readonly T[]>(rows());
   const pending = shallowRef(false);
   const revealing = shallowRef(false);
   let startedAt = 0;
   let finishTimer: ReturnType<typeof setTimeout> | undefined;
   let revealTimer: ReturnType<typeof setTimeout> | undefined;

   function cancelTimers() {
      clearTimeout(finishTimer);
      clearTimeout(revealTimer);
   }

   watch(
      () => [context(), loading(), rows()] as const,
      ([scope, busy, currentRows], previous) => {
         const changedContext = previous && scope !== previous[0];
         cancelTimers();
         if (changedContext) {
            displayedRows.value = [];
            pending.value = false;
            revealing.value = false;
            if (!busy) return;
         }
         if (busy) {
            if (!pending.value) startedAt = Date.now();
            pending.value = true;
            revealing.value = false;
            return;
         }
         if (!pending.value) {
            displayedRows.value = currentRows;
            revealing.value = false;
            return;
         }
         finishTimer = setTimeout(
            () => {
               displayedRows.value = rows();
               pending.value = false;
               revealing.value = true;
               revealTimer = setTimeout(() => {
                  revealing.value = false;
               }, REVEAL_MS);
            },
            Math.max(0, MINIMUM_LOADING_MS - (Date.now() - startedAt))
         );
      },
      { immediate: true, flush: 'sync' }
   );
   onBeforeUnmount(cancelTimers);
   return { displayedRows, pending, revealing };
}
