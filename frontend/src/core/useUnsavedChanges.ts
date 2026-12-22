import { onMounted, onUnmounted } from 'vue';
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router';
import { confirmAction } from './confirmation';

export function useUnsavedChanges(
   isDirty: () => boolean,
   shouldConfirmNavigation: () => boolean = () => true
) {
   async function confirmNavigation() {
      return !shouldConfirmNavigation() || !isDirty() || await confirmAction('Изменения не сохранены. Покинуть страницу?', {
         title: 'Несохранённые изменения',
         confirmLabel: 'Покинуть страницу',
      });
   }

   function warnBeforeUnload(event: BeforeUnloadEvent) {
      if (isDirty()) {
         event.preventDefault();
         event.returnValue = '';
      }
   }

   onMounted(() => window.addEventListener('beforeunload', warnBeforeUnload));
   onUnmounted(() => window.removeEventListener('beforeunload', warnBeforeUnload));
   onBeforeRouteLeave(confirmNavigation);
   onBeforeRouteUpdate((to, from) => to.path === from.path || confirmNavigation());
}
