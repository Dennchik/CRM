<script setup lang="ts">
import {  onMounted } from 'vue';

import { useAuthStore } from '@/stores/auth';
import ConfirmationDialog from '@/core/ConfirmationDialog.vue';

const authStore = useAuthStore();



onMounted(() => {
   authStore.restoreSession();
});


</script>

<template>
   <RouterView />
   <ConfirmationDialog />
</template>
