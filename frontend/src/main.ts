import { createApp } from 'vue';
import { createPinia } from 'pinia';
import PrimeVue from 'primevue/config';
import Aura from '@primeuix/themes/aura';
import Button from 'primevue/button';
import 'primeicons/primeicons.css';

import App from './App.vue';
import router from './router';
import { setUnauthorizedHandler } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import './scss/app.scss';

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);
app.use(PrimeVue, {
   theme: {
      preset: Aura,
   },
});

app.component('Button', Button);

const authStore = useAuthStore(pinia);
setUnauthorizedHandler(() => {
   void authStore.logout().then(() => {
      router.push({ name: 'login' });
   });
});

app.mount('#app');
