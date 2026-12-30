<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue';
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router';
import CustomSelect from '@/core/CustomSelect.vue';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import {
   stockActionAllowed,
   useStockCommands,
   type StockAction,
} from '../composables/useStockCommands';
import '@/scss/components/warehouse-editor.scss';
import type { StockDocument } from '../types';
const props = defineProps<{ documents: StockDocument[]; disabled: boolean }>();
const emit = defineEmits<{ refresh: []; busy: [value: boolean] }>();
const auth = useAuthStore();
const action = shallowRef<StockAction | ''>('');
const reason = shallowRef('');
const confirming = shallowRef(false);
const { busy, messages, run } = useStockCommands();
const pending = computed(() => busy.value || confirming.value);
watch(pending, (value) => emit('busy', value), { flush: 'sync' });
watch(
   () => [props.documents.length, pending.value],
   () => {
      if (!props.documents.length && !pending.value) {
         action.value = '';
         reason.value = '';
      }
   }
);
const options = computed(() => [
   { value: '', label: 'Выберите действие' },
   {
      value: 'post',
      label: 'Провести',
      disabled: props.documents.some(
         (document) => !stockActionAllowed(document, 'post')
      ),
   },
   {
      value: 'reverse',
      label: 'Отменить проведение',
      disabled: props.documents.some(
         (document) => !stockActionAllowed(document, 'reverse')
      ),
   },
]);
watch(
   () => auth.tenantId,
   () => {
      action.value = '';
      reason.value = '';
      messages.value = [];
   }
);
const allowed = computed(
   () =>
      !!action.value &&
      !!props.documents.length &&
      props.documents.every((document) =>
         stockActionAllowed(document, action.value as StockAction)
      ) &&
      (action.value !== 'reverse' || !!reason.value.trim())
);
async function apply() {
   if (!allowed.value || pending.value || props.disabled || !action.value)
      return;
   const tenantId = auth.tenantId;
   const documents = [...props.documents];
   const operation = action.value;
   const explanation = reason.value.trim();
   confirming.value = true;
   try {
      const text =
         operation === 'post'
            ? `Провести выбранные документы (${documents.length})? Остатки изменятся по строкам документов.`
            : `Отменить проведение выбранных документов (${documents.length}) через сторно? История сохранится, остатки изменятся обратными движениями. Причина: ${explanation}`;
      if (
         !(await confirmAction(text, {
            title:
               operation === 'post'
                  ? 'Проведение документов'
                  : 'Отмена проведения',
            confirmLabel:
               operation === 'post' ? 'Провести' : 'Выполнить сторно',
         }))
      )
         return;
      if (auth.tenantId !== tenantId) return;
      if (await run(documents, operation, explanation)) emit('refresh');
   } finally {
      confirming.value = false;
   }
}
onBeforeRouteLeave(() => !pending.value);
onBeforeRouteUpdate(() => !pending.value);
</script>

<template>
   <div class="warehouse-register__bulk">
      <div class="warehouse-register__bulk-controls">
         <CustomSelect
            v-model="action"
            :options="options"
            accessible-label="Действие с выбранными документами"
            placeholder="Выберите действие"
            selection-style="check"
            :disabled="disabled || pending || !documents.length"
         />
         <button
            class="button button--primary"
            type="button"
            :disabled="disabled || pending || !allowed"
            @click="apply"
         >
            <span>{{ pending ? 'Выполнение…' : 'Применить' }}</span>
         </button>
      </div>
      <label v-if="action === 'reverse'" class="warehouse-editor__field"
         ><span>Причина отмены проведения (обязательно)</span
         ><textarea
            v-model="reason"
            rows="2"
            maxlength="4000"
            :disabled="pending"
         />
      </label>
      <div
         v-if="messages.length"
         class="warehouse-register__bulk-result"
         role="status"
      >
         <p v-for="(message, index) in messages" :key="index">{{ message }}</p>
      </div>
   </div>
</template>
