import { createRouter, createWebHistory } from 'vue-router';

import { AUTH_TOKEN_KEY } from '@/core/constants';

const router = createRouter({
   history: createWebHistory(import.meta.env.BASE_URL),
   routes: [
      {
         path: '/',
         name: 'dashboard',
         component: () => import('@/modules/dashboard/pages/DashboardPage.vue'),
         meta: { requiresAuth: true },
      },
      {
         path: '/login',
         name: 'login',
         component: () => import('@/modules/auth/pages/LoginPage.vue'),
      },
      {
         path: '/register',
         name: 'register',
         component: () => import('@/modules/auth/pages/RegisterPage.vue'),
      },
   ],
});

router.beforeEach((to) => {
   const token = localStorage.getItem(AUTH_TOKEN_KEY);
   if (to.meta.requiresAuth && !token) {
      return { name: 'login' };
   }
   if ((to.name === 'login' || to.name === 'register') && token) {
      return { name: 'dashboard' };
   }
   return true;
});

export default router;