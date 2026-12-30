<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import {
   stockActionAllowed,
   useStockCommands,
   type StockAction,
} from '../composables/useStockCommands';
import type { StockDocument } from '../types';

const props = defineProps<{
   document: StockDocument | null;
   documentId: string;
   disabled: boolean;
   blockedText: string;
}>();
const emit = defineEmits<{ refresh: []; busy: [value: boolean] }>();
const auth = useAuthStore();
const { busy, messages, succeeded, run } = useStockCommands();
const confirming = shallowRef(false);
const reasonAction = shallowRef<'cancel' | 'reverse' | ''>('');
const reason = shallowRef('');
const pending = computed(() => busy.value || confirming.value);
const role = computed(() => auth.currentMembership?.role_code ?? '');
const mayPost = computed(() => ['owner', 'admin'].includes(role.value));
const mayCancel = computed(() =>
   ['owner', 'admin', 'member'].includes(role.value)
);
watch(pending, (value) => emit('busy', value), { flush: 'sync' });
watch(
   () => [props.documentId, auth.tenantId],
   () => {
      reasonAction.value = '';
      reason.value = '';
      messages.value = [];
   }
);

const labels: Record<StockAction, string> = {
   post: 'Провести документ',
   reverse: 'Выполнить сторно',
   cancel: 'Отменить черновик',
};
function allowed(action: StockAction) {
   return (
      !!props.document &&
      stockActionAllowed(props.document, action) &&
      (action === 'cancel' ? mayCancel.value : mayPost.value)
   );
}
function selectReason(action: 'cancel' | 'reverse') {
   if (props.disabled || pending.value || !allowed(action)) return;
   reasonAction.value = action;
   reason.value = '';
}
async function apply(action: StockAction) {
   if (props.disabled || pending.value || !allowed(action) || !props.document)
      return;
   const explanation = action === 'post' ? '' : reason.value.trim();
   if (action !== 'post' && (!explanation || explanation.length > 4000)) return;
   const snapshot = { ...props.document };
   const tenantId = auth.tenantId;
   confirming.value = true;
   try {
      const description =
         action === 'post'
            ? 'Остатки изменятся по сохранённым строкам документа.'
            : action === 'reverse'
              ? `Будет создан отдельный документ с обратными движениями. Исходный документ и история сохранятся. Причина: ${explanation}`
              : `Черновик станет недоступен для редактирования. Остатки не изменятся. Причина: ${explanation}`;
      if (
         !(await confirmAction(
            `Документ № ${snapshot.number}. ${description}`,
            {
               title: labels[action],
               confirmLabel: labels[action],
            }
         ))
      )
         return;
      if (
         auth.tenantId !== tenantId ||
         props.disabled ||
         props.document?.id !== snapshot.id ||
         props.document.version !== snapshot.version
      )
         return;
      if (await run([snapshot], action, explanation)) {
         if (succeeded.value) {
            messages.value = [
               action === 'post'
                  ? 'Документ проведён. Остатки обновлены.'
                  : action === 'cancel'
                    ? 'Черновик отменён. Остатки не изменены.'
                    : 'Документ сторнирован. Созданы обратные движения; ссылка на сторно доступна в истории.',
            ];
         }
         reasonAction.value = '';
         reason.value = '';
         emit('refresh');
      }
   } finally {
      confirming.value = false;
   }
}
</script>

<template>
   <section
      v-if="
         pending ||
         messages.length ||
         (document &&
            (allowed('post') || allowed('reverse') || allowed('cancel')))
      "
      class="warehouse-editor__section"
      aria-label="Действия с документом"
   >
      <div v-if="document" class="stock-document__commands">
         <button
            v-if="allowed('post')"
            class="button button--primary"
            type="button"
            :disabled="disabled || pending"
            @click="apply('post')"
         >
            <span>Провести документ</span>
         </button>
         <button
            v-if="allowed('reverse')"
            class="button button--primary"
            type="button"
            :disabled="disabled || pending"
            @click="selectReason('reverse')"
         >
            <span>Сторнировать документ</span>
         </button>
         <button
            v-if="allowed('cancel')"
            class="button"
            type="button"
            :disabled="disabled || pending"
            @click="selectReason('cancel')"
         >
            <span>Отменить черновик</span>
         </button>
      </div>
      <p v-if="document && blockedText" class="warehouse-editor__hint">
         {{ blockedText }}
      </p>
      <form
         v-if="document && reasonAction && allowed(reasonAction)"
         class="stock-document__command-reason"
         @submit.prevent="apply(reasonAction)"
      >
         <label class="warehouse-editor__field"
            ><span
               >{{
                  reasonAction === 'cancel'
                     ? 'Причина отмены черновика'
                     : 'Причина сторно'
               }}
               (обязательно)</span
            >
            <textarea
               v-model="reason"
               rows="2"
               maxlength="4000"
               required
               :disabled="disabled || pending"
            />
         </label>
         <div class="stock-document__commands">
            <button
               class="button button--primary"
               type="submit"
               :disabled="disabled || pending || !reason.trim()"
            >
               <span>{{ labels[reasonAction] }}</span>
            </button>
            <button
               class="button"
               type="button"
               :disabled="pending"
               @click="reasonAction = ''"
            >
               <span>Закрыть</span>
            </button>
         </div>
      </form>
      <p v-if="pending" class="warehouse-editor__hint" role="status">
         Выполнение действия…
      </p>
      <div
         v-if="messages.length"
         class="warehouse-register__bulk-result"
         role="status"
      >
         <p v-for="(message, index) in messages" :key="index">{{ message }}</p>
      </div>
   </section>
</template>
