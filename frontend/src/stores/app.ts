import { defineStore } from 'pinia';

import { APP_VERSION } from '@/core/constants';

export const useAppStore = defineStore('app', {
   state: () => ({
      version: APP_VERSION,
   }),
});
