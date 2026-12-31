<script setup lang="ts">
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { productRoutePolicies } from '@/modules/platform/productRoutes';
const router = useRouter();
const route = useRoute();
const retryTarget = computed(() => {
   const target = route.query.returnTo;
   if (
      typeof target !== 'string' ||
      !target.startsWith('/') ||
      target.startsWith('//') ||
      target.includes('\\')
   )
      return '/';
   const resolved = router.resolve(target);
   return Object.hasOwn(productRoutePolicies, String(resolved.name))
      ? target
      : '/';
});
</script>

<template>
   <section class="dashboard">
      <h1 class="dashboard__title">Раздел недоступен</h1>
      <p class="dashboard__description">
         Для работы нужен активный продукт и необходимые права в текущей
         организации. Обратитесь к администратору организации.
      </p>
      <RouterLink class="button" :to="retryTarget">Проверить снова</RouterLink>
      <RouterLink :to="{ name: 'dashboard' }">На рабочий стол</RouterLink>
   </section>
</template>
