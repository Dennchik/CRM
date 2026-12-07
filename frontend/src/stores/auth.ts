import { defineStore } from 'pinia';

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
         this.setToken(data.access_token);
         await this.fetchMe();
      },
      async login(payload: LoginPayload) {
         const { data } = await api.post<{ access_token: string }>('/auth/login', payload);
         this.setToken(data.access_token);
         await this.fetchMe();
      },
      async fetchMe() {
         const { data } = await api.get<MeResponse>('/auth/me');
         this.user = data;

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