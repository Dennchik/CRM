import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../..');

export const paths = {
   fonts: {
      src: resolve(frontendRoot, 'public/fonts'),
      dest: resolve(frontendRoot, 'src/scss/core/_fonts.scss'),
   },

   scss: {
      src: resolve(frontendRoot, 'src/scss'),
   },

   webp: {
      src: resolve(frontendRoot, 'public/img'),
   },
};
