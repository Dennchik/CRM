import { acceptHMRUpdate, defineStore } from 'pinia';

import { api } from '@/core/api';
import { AUTH_TENANT_KEY, AUTH_TOKEN_KEY } from '@/core/constants';
import type { LoginPayload, MeResponse, RegisterPayload } from '@/modules/auth/types';

export const useAuthStore = defineStore('auth', {
   state: () => ({
      token: localStorage.getItem(AUTH_TOKEN_KEY) as string | null,
      tenantId: localStorage.getItem(AUTH_TENANT_KEY) as string | null,
      user: null as MeResponse | null,
   }),
   getters: {
      isAuthenticated: (state) => Boolean(state.token),
      memberships: (state) => state.user?.memberships.filter((item) => item.is_active) ?? [],
   },
   actions: {
      async register(payload: RegisterPayload) {
         const { data } = await api.post<{ access_token: string }>('/auth/register', payload);
         await this.startSession(data.access_token);
      },
      async login(payload: LoginPayload) {
         const { data } = await api.post<{ access_token: string }>('/auth/login', payload);
         await this.startSession(data.access_token);
      },
      // Сессия сохраняется только целиком: токен без загруженного пользователя
      // оставил бы шапку в состоянии «вошёл» без имени и организации.
      async startSession(token: string) {
         this.setToken(token);
         try {
            await this.fetchMe();
         } catch (error) {
            this.logout();
            throw error;
         }
      },
      async fetchMe() {
         const { data } = await api.get<MeResponse>('/auth/me');
         // Неполный контракт (например, старый backend без organization_name)
         // не должен ломать шапку: Select падает на undefined-названии.
         this.user = {
            ...data,
            memberships: data.memberships.map((item) => ({
               ...item,
               organization_name: item.organization_name ?? 'Организация',
            })),
         };

         const active = data.memberships.filter((item) => item.is_active);
         const tenantIsValid = active.some((item) => item.tenant_id === this.tenantId);
         if (!tenantIsValid) {
            this.setTenant(active[0]?.tenant_id ?? null);
         }
      },
      setToken(token: string) {
         this.token = token;
         localStorage.setItem(AUTH_TOKEN_KEY, token);
      },
      setTenant(tenantId: string | null) {
         this.tenantId = tenantId;
         if (tenantId) {
            localStorage.setItem(AUTH_TENANT_KEY, tenantId);
         } else {
            localStorage.removeItem(AUTH_TENANT_KEY);
         }
      },
      logout() {
         this.token = null;
         this.user = null;
         this.setTenant(null);
         localStorage.removeItem(AUTH_TOKEN_KEY);
      },
   },
});

if (import.meta.hot) {
   import.meta.hot.accept(acceptHMRUpdate(useAuthStore, import.meta.hot));
}