import { createRouter, createWebHistory } from 'vue-router';

import { useAuthStore } from '@/stores/auth';

const router = createRouter({
   history: createWebHistory(import.meta.env.BASE_URL),
   routes: [
      {
         path: '/',
         component: () => import('@/modules/workspace/components/WorkspaceLayout.vue'),
         meta: { requiresAuth: true },
         children: [
            {
               path: '',
               name: 'dashboard',
               component: () => import('@/modules/dashboard/pages/DashboardPage.vue'),
            },
         ],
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

router.beforeEach(async (to) => {
   const authStore = useAuthStore();
   if (!authStore.isAuthenticated) {
      await authStore.restoreSession();
   }
   if (to.meta.requiresAuth && !authStore.isAuthenticated) {
      return { name: 'login' };
   }
   if ((to.name === 'login' || to.name === 'register') && authStore.isAuthenticated) {
      return { name: 'dashboard' };
   }
   return true;
});

export default router;