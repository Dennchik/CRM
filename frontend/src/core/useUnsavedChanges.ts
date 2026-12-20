import { onMounted, onUnmounted } from 'vue';
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router';

export function useUnsavedChanges(isDirty: () => boolean) {
   function confirmNavigation() {
      return !isDirty() || window.confirm('Изменения не сохранены. Покинуть страницу?');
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
