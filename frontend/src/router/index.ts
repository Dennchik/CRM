import { createRouter, createWebHistory } from 'vue-router';

const router = createRouter({
   history: createWebHistory(import.meta.env.BASE_URL),
   routes: [
      {
         path: '/',
         name: 'dashboard',
         component: () => import('@/modules/dashboard/pages/DashboardPage.vue'),
      },
   ],
});

export default router;
