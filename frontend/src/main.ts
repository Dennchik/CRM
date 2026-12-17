import { createApp } from 'vue';
import { createPinia } from 'pinia';
import PrimeVue from 'primevue/config';
import Nora from '@primeuix/themes/nora';
import { definePreset } from '@primeuix/themes';
import Button from 'primevue/button';
import 'primeicons/primeicons.css';

import App from './App.vue';
import router from './router';
import { setUnauthorizedHandler } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import './scss/app.scss';

const app = createApp(App);
const pinia = createPinia();
const MyPreset = definePreset(Nora, {
   semantic: {
      primary: {
         50: '{indigo.50}',
         100: '{indigo.100}',
         200: '{indigo.200}',
         300: '{indigo.300}',
         400: '{indigo.400}',
         500: '{indigo.500}',
         600: '{indigo.600}',
         700: '{indigo.700}',
         800: '{indigo.800}',
         900: '{indigo.900}',
         950: '{indigo.950}',
      },
      surface: {
         0: '#ffffff',
         50: 'light-dark({stone.50}, {zinc.50})',
         100: 'light-dark({stone.100}, {zinc.100})',
         200: 'light-dark({stone.200}, {zinc.200})',
         300: 'light-dark({stone.300}, {zinc.300})',
         400: 'light-dark({stone.400}, {zinc.400})',
         500: 'light-dark({stone.500}, {zinc.500})',
         600: 'light-dark({stone.600}, {zinc.600})',
         700: 'light-dark({stone.700}, {zinc.700})',
         800: 'light-dark({stone.800}, {zinc.800})',
         900: 'light-dark({stone.900}, {zinc.900})',
         950: 'light-dark({stone.950}, {zinc.950})',
      },
      typography: {
         lineHeight: '1.5',
         fontFamily: 'inherit',
         fontWeight: 'normal',
         fontSize: '1.6rem',
      },
      components: {
         button: {
            root: {
               paddingX: '1.6rem',
               paddingY: '1,4rem',
               borderRadius: '100vh',
            },
            extend: {
               accent: {
                  color: '#f59e0b',
                  inverseColor: '#ffffff',
               },
            },
            css: `
               .p-button-accent {
                   background: dt('button.accent.color');
                   color: dt('button.accent.inverse.color');
                   transition-duration: dt('my.transition.fast');
               }
               `,
         },
         select: {
            fontSize: '{form.field.font.size}',
            fontWeight: '{form.field.font.weight}',
         },
      },
   },
});
app.use(pinia);
app.use(router);
app.use(PrimeVue, {
   theme: {
      preset: MyPreset,
      options: {
         prefix: 'p',
         // Тёмная тема не включается системной схемой ОС: интерфейс проектировался
         // светлым, а 'system' красил поля в почти чёрный на тёмной Windows.
         // Тёмный режим возможен явным классом .crystal-dark на <html>.
         darkModeSelector: '.crystal-dark',
         cssLayer: false,
         cssVariables: true,
      },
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
