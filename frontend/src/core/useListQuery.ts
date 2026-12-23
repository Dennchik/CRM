import { toValue, watch, type Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';

export function useListQuery(
   offset: Ref<number>, limit: number | Ref<number>,
   values: () => Record<string, string | null>,
   restore: (query: Record<string, string>) => void,
   load: () => Promise<void>,
) {
   const route = useRoute();
   const router = useRouter();
   watch(() => route.query, (query) => {
      const clean: Record<string, string> = {};
      for (const [key, value] of Object.entries(query)) {
         if (typeof value === 'string') clean[key] = value;
      }
      restore(clean);
      const page = Number(clean.page);
      offset.value = Number.isSafeInteger(page) && page > 1 ? (page - 1) * toValue(limit) : 0;
      void load();
   }, { immediate: true });

   function sync() {
      const query = { ...route.query };
      for (const [key, value] of Object.entries(values())) {
         if (value) query[key] = value;
         else delete query[key];
      }
      if (offset.value) query.page = String(offset.value / toValue(limit) + 1);
      else delete query.page;
      if (router.resolve({ query }).fullPath === router.resolve({ query: route.query }).fullPath) void load();
      else void router.push({ query, hash: route.hash });
   }
   return { sync };
}
