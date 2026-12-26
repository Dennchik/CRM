import { createApp } from 'vue';
import { createPinia } from 'pinia';
import PrimeVue from 'primevue/config';
// import Nora from '@primeuix/themes/nora';
// import { definePreset } from '@primeuix/themes';
import 'primeicons/primeicons.css';
import { isNavigationFailure } from 'vue-router';

import App from './App.vue';
import router from './router';
import { setUnauthorizedHandler } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import './scss/app.scss';

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);
app.use(PrimeVue, { unstyled: true });

const authStore = useAuthStore(pinia);

let isLoggingOut = false;

setUnauthorizedHandler(() => {
   if (isLoggingOut) return; // ← вот это и есть защита
   isLoggingOut = true;

   authStore
      .logout()
      .catch(() => {})
      .finally(() => {
         router
            .replace({ name: 'login' })
            .catch((err) => {
               if (!isNavigationFailure(err)) {
                  console.error('[router] navigation failed:', err);
               }
            })
            .finally(() => {
               isLoggingOut = false; // разблокируем после завершения навигации
            });
      });
});
app.mount('[data-crm-app]');
