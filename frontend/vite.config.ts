//! ✅ vite.config.js
// noinspection JSValidateTypes
//* ✅ Plugins
import autoprefixer from 'autoprefixer';
import vue from '@vitejs/plugin-vue';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import postcssMediaMinMax from 'postcss-media-minmax';
import sortMediaQueries from 'postcss-sort-media-queries';
import { defineConfig } from 'vite';
//* ✅ config
import { app } from './vite/config/app.js';
//* ✅ Path
import { paths } from './vite/config/path.js';
import { fonts } from './vite/tasks/fonts.js';
import { fontStyle } from './vite/tasks/fontsStyle.js';
import { convertImagesToWebp } from './vite/tasks/webp.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
//* ✅ Вызываем fontStyle ДО конфигурации
fonts(paths.fonts.src);
export default defineConfig(({ command }) => {
   const isProd = command === 'build';

   return {
      plugins: [vue(), fontStyle(), convertImagesToWebp(app.webp)],

      dev: {
         sourcemap: {
            css: !isProd,
         },
      },

      css: {
         postcss: {
            plugins: isProd
               ? [
                    postcssMediaMinMax(app.postcssMediaMinMax),
                    sortMediaQueries(app.postcssSortMediaQueries),
                    autoprefixer(app.autoprefixer),
                 ]
               : [],
         },
         preprocessorOptions: {
            scss: {},
         },
      },

      resolve: {
         alias: {
            '@': resolve(__dirname, 'src'),
         },
      },

      build: {
         outDir: resolve(__dirname, '../backend/dist'),
         // Явно разрешаем Vite очищать outDir, даже если он вне корня проекта
         emptyOutDir: true,
         rolldownOptions: {
            output: {
               codeSplitting: {
                  groups: [
                     {
                        name: 'vendor-primevue',
                        test: /[\\/]node_modules[\\/](?:primevue|@primeuix|primeicons)[\\/]/,
                        priority: 30,
                     },
                     {
                        name: 'vendor-vue',
                        test: /[\\/]node_modules[\\/](?:vue|@vue|pinia|vue-router)[\\/]/,
                        priority: 20,
                     },
                     {
                        name: 'vendor-utils',
                        test: /[\\/]node_modules[\\/](?:axios|dayjs)[\\/]/,
                        priority: 10,
                     },
                     {
                        name: 'vendor',
                        test: /[\\/]node_modules[\\/]/,
                        priority: 0,
                     },
                  ],
               },
            },
         },
      },

      server: {
         port: 5174,
         strictPort: true,
         proxy: {
            '/api': {
               target: 'http://127.0.0.1:8001',
               changeOrigin: true,
            },
         },
      },
   };
});
