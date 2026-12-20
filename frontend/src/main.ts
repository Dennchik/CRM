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
      // Палитра Crystal: холодный синий акцент вместо стандартного индиго.
      primary: {
         50: '#eef3ff',
         100: '#dbe6ff',
         200: '#bcd0ff',
         300: '#93b1ff',
         400: '#6b8ef7',
         500: '#4a6ee8',
         600: '#3554d6',
         700: '#2a45b8',
         800: '#233a98',
         900: '#1e327a',
         950: '#111c47',
      },
      typography: {
         lineHeight: '1.5',
         fontFamily: 'inherit',
         fontWeight: 'normal',
         fontSize: '1.6rem',
      },
      colorScheme: {
         light: {
            // Собственная холодная светлая поверхность вместо slate по умолчанию.
            surface: {
               0: '#ffffff',
               50: '#f7f9fd',
               100: '#eef2fa',
               200: '#dfe6f3',
               300: '#c7d2e7',
               400: '#95a5c4',
               500: '#647596',
               600: '#4b5b7c',
               700: '#394764',
               800: '#232f4b',
               900: '#131c35',
               950: '#0a1228',
            },
            primary: {
               color: '{primary.600}',
               contrastColor: '#ffffff',
               hoverColor: '{primary.700}',
               activeColor: '{primary.800}',
            },
            highlight: {
               background: '{primary.600}',
               focusBackground: '{primary.700}',
               color: '#ffffff',
               focusColor: '#ffffff',
            },
            formField: {
               background: '#ffffff',
               disabledBackground: '#eef2fa',
               filledBackground: '#f7f9fd',
               filledHoverBackground: '#f7f9fd',
               filledFocusBackground: '#ffffff',
               borderColor: '#c3cfe6',
               hoverBorderColor: '#93a9d8',
               focusBorderColor: '#3554d6',
               invalidBorderColor: '#b42318',
               color: '#0b1738',
               disabledColor: '#5c6985',
               placeholderColor: '#5c6985',
               invalidPlaceholderColor: '#b42318',
               floatLabelColor: '#5c6985',
               floatLabelFocusColor: '#3554d6',
               floatLabelActiveColor: '#5c6985',
               floatLabelInvalidColor: '#b42318',
               iconColor: '#3c4a68',
               shadow: 'none',
            },
            text: {
               color: '#0b1738',
               hoverColor: '#08122c',
               mutedColor: '#5c6985',
               hoverMutedColor: '#3c4a68',
            },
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

app.mount('[data-crm-app]');
