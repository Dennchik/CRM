<script setup lang="ts">
import { nextTick, watch } from 'vue';
import { activeConfirmation, answerConfirmation } from './confirmation';
import '../scss/components/confirmation-dialog.scss';

let previousFocus: HTMLElement | null = null;

watch(activeConfirmation, async (request, oldRequest) => {
   if (request && !oldRequest) {
      previousFocus =
         document.activeElement instanceof HTMLElement
            ? document.activeElement
            : null;
   }
   await nextTick();
   if (request) {
      document
         .querySelector<HTMLButtonElement>('[data-confirm-cancel]')
         ?.focus();
   } else {
      previousFocus?.focus();
      previousFocus = null;
   }
});

function handleKeydown(event: KeyboardEvent) {
   if (event.key === 'Escape') {
      event.preventDefault();
      answerConfirmation(false);
   }
   if (event.key !== 'Tab') return;
   const buttons = Array.from(
      document.querySelectorAll<HTMLButtonElement>('[data-confirm-action]')
   );
   const first = buttons[0];
   const last = buttons[buttons.length - 1];
   if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
   } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
   }
}
</script>

<template>
   <Teleport to="body">
      <div
         v-if="activeConfirmation"
         class="confirmation-dialog"
         @keydown="handleKeydown"
      >
         <div
            data-confirm-dialog
            class="confirmation-dialog__panel"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirmation-title"
            aria-describedby="confirmation-message"
         >
            <h2 id="confirmation-title" class="confirmation-dialog__title">
               {{ activeConfirmation.title }}
            </h2>
            <p id="confirmation-message" class="confirmation-dialog__message">
               {{ activeConfirmation.message }}
            </p>
            <div class="confirmation-dialog__actions">
               <button
                  data-confirm-action
                  data-confirm-cancel
                  type="button"
                  class="button button--confirm"
                  @click="answerConfirmation(false)"
               >
                  <span>Отмена</span>
               </button>
               <button
                  data-confirm-action
                  type="button"
                  class="button button--primary"
                  :class="{
                     'confirmation-dialog__confirm--danger':
                        activeConfirmation.tone === 'danger',
                  }"
                  @click="answerConfirmation(true)"
               >
                  <span>{{ activeConfirmation.confirmLabel }}</span>
               </button>
            </div>
         </div>
      </div>
   </Teleport>
</template>
