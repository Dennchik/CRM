import { createApp } from 'vue';
import { createPinia } from 'pinia';
import PrimeVue from 'primevue/config';
import Aura from '@primeuix/themes/aura';
import Button from 'primevue/button';
import 'primeicons/primeicons.css';

import App from './App.vue';
import router from './router';
import './scss/app.scss';

const app = createApp(App);

app.use(createPinia());
app.use(router);
app.use(PrimeVue, {
   theme: {
      preset: Aura,
   },
});

app.component('Button', Button);
app.mount('#app');
