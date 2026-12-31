<script setup lang="ts">
import { useWarehouseAccessStore } from '../access';

const access = useWarehouseAccessStore();
</script>

<template>
   <section class="warehouse-unavailable">
      <h1>Складской учёт недоступен</h1>
      <p v-if="access.error" role="alert">
         Не удалось проверить доступ. Попробуйте открыть раздел ещё раз.
      </p>
      <p v-else>
         Для работы нужен активный складской продукт и необходимые права в
         текущей организации. Обратитесь к администратору организации.
      </p>
      <div class="warehouse-unavailable__actions">
         <RouterLink
            class="button button--primary"
            :to="{ name: 'warehouse-documents' }"
         >
            <span>Проверить снова</span>
         </RouterLink>
         <RouterLink class="button" :to="{ name: 'dashboard' }">
            <span>На рабочий стол</span>
         </RouterLink>
      </div>
   </section>
</template>

<style lang="scss">
.warehouse-unavailable {
   display: grid;
   gap: 16px;

   padding: 24px;
   border-radius: 12px;

   color: var(--crystal-text, #13203a);

   background: var(--crystal-surface, #fff);

   // .warehouse-unavailable__actions
   &__actions {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
   }
}
</style>
