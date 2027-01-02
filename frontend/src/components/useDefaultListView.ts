import { computed, shallowRef, watch } from 'vue';
import { useWorkspacePreferences } from '@/modules/dashboard/useWorkspacePreferences';
import {
   hasExplicitViewQuery,
   viewFingerprint,
   type ListViewResource,
   type SavedListView,
} from './list-views';

interface DefaultViewOptions {
   resource: () => ListViewResource;
   identity: () => string;
   ready: () => boolean;
   items: () => SavedListView[];
   query: () => Record<string, string>;
   routeQuery: () => Record<string, unknown>;
   apply: (id: string) => Promise<void>;
}

export function useDefaultListView(options: DefaultViewOptions) {
   const preferences = useWorkspacePreferences();
   const defaultId = computed(
      () =>
         preferences.preference.value.layout.list_defaults?.[
            options.resource()
         ] ?? ''
   );
   const defaultReady = computed(
      () =>
         preferences.ready.value &&
         !preferences.loading.value &&
         !preferences.conflict.value
   );
   const defaultBusy = preferences.saving;
   const defaultError = shallowRef('');
   const touched = shallowRef(false),
      attempted = shallowRef(false);
   let initialQuery = '',
      explicit = false;
   const fingerprint = () =>
      viewFingerprint({ query: options.query(), columns: [] });
   watch(
      options.identity,
      () => {
         touched.value = false;
         attempted.value = false;
         defaultError.value = '';
         initialQuery = fingerprint();
         explicit = hasExplicitViewQuery(
            options.resource(),
            options.routeQuery()
         );
      },
      { immediate: true, flush: 'sync' }
   );
   watch(
      () => [
         options.identity(),
         options.ready(),
         defaultReady.value,
         defaultBusy.value,
         defaultId.value,
      ],
      () => {
         if (
            attempted.value ||
            !options.ready() ||
            !defaultReady.value ||
            defaultBusy.value
         )
            return;
         attempted.value = true;
         if (touched.value || explicit || initialQuery !== fingerprint())
            return;
         const item = options
            .items()
            .find((item) => item.id === defaultId.value);
         if (item) void options.apply(item.id);
      },
      { immediate: true, flush: 'post' }
   );

   async function setDefault(id: string | null) {
      touched.value = true;
      attempted.value = true;
      defaultError.value = '';
      const scope = options.identity();
      if (!defaultReady.value || defaultBusy.value) return false;
      const result = await preferences.setListDefault(options.resource(), id);
      if (scope !== options.identity()) return false;
      if (!result)
         defaultError.value =
            preferences.error.value ||
            'Не удалось сохранить выбор по умолчанию. Обновите настройки и повторите.';
      return result;
   }
   return {
      defaultId,
      defaultReady,
      defaultBusy,
      defaultError,
      setDefault,
      markInteracted: () => {
         touched.value = true;
      },
      reloadDefaults: async () => {
         const loaded = await preferences.load();
         if (loaded) defaultError.value = '';
         return loaded;
      },
   };
}
