import { acceptHMRUpdate, defineStore } from 'pinia';

import {
   api,
   clearSessionHint,
   refreshSession,
   setAccessToken,
} from '@/core/api';
import { AUTH_TENANT_KEY } from '@/core/constants';
import type {
   CreateOrganizationPayload,
   LoginPayload,
   MeResponse,
   OrganizationProvisioningResponse,
   ProfileUpdate,
   RegisterPayload,
} from '@/modules/auth/types';

let restorePromise: Promise<boolean> | null = null;

export const useAuthStore = defineStore('auth', {
   state: () => ({
      // Access-токен живёт только в памяти; постоянное хранение — httpOnly refresh-cookie.
      token: null as string | null,
      tenantId: localStorage.getItem(AUTH_TENANT_KEY) as string | null,
      user: null as MeResponse | null,
      avatarUrl: null as string | null,
      presence: 'unknown' as 'online' | 'unknown',
      isPlatformOperator: false,
   }),
   getters: {
      isAuthenticated: (state) => Boolean(state.token),
      memberships: (state) =>
         state.user?.memberships.filter((item) => item.is_active) ?? [],
      currentMembership: (state) =>
         state.user?.memberships.find(
            (item) => item.tenant_id === state.tenantId
         ) ?? null,
   },
   actions: {
      async register(payload: RegisterPayload) {
         const { data } = await api.post<{ access_token: string }>(
            '/auth/register',
            payload
         );
         await this.startSession(data.access_token);
      },
      async login(payload: LoginPayload) {
         const { data } = await api.post<{ access_token: string }>(
            '/auth/login',
            payload
         );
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
         await this.fetchAvatar();

         const active = data.memberships.filter((item) => item.is_active);
         const tenantIsValid = active.some(
            (item) => item.tenant_id === this.tenantId
         );
         if (!tenantIsValid) {
            this.setTenant(active[0]?.tenant_id ?? null);
         }
         await this.fetchPlatformAccess();
      },
      async fetchPlatformAccess() {
         this.isPlatformOperator = false;
         try {
            const { data } = await api.get<{ is_platform_operator: boolean }>(
               '/platform/tdm/access'
            );
            this.isPlatformOperator = data.is_platform_operator;
         } catch {
            this.isPlatformOperator = false;
         }
      },
      async createOrganization(
         payload: CreateOrganizationPayload
      ): Promise<OrganizationProvisioningResponse> {
         const { data } = await api.post<OrganizationProvisioningResponse>(
            '/organizations',
            payload
         );
         return data;
      },
      async updateProfile(payload: ProfileUpdate, tenantId: string) {
         const { data } = await api.patch<MeResponse>(
            '/auth/profile',
            payload,
            {
               headers: { 'X-Tenant-ID': tenantId },
            }
         );
         this.user = data;
      },
      async fetchAvatar() {
         if (this.avatarUrl) URL.revokeObjectURL(this.avatarUrl);
         this.avatarUrl = null;
         if (!this.user?.has_avatar) return;
         try {
            const { data } = await api.get<Blob>('/auth/avatar', {
               responseType: 'blob',
            });
            this.avatarUrl = URL.createObjectURL(data);
         } catch {
            // Ошибка загрузки фото не прерывает восстановление сессии.
         }
      },
      async updateAvatar(image: Blob) {
         const { data } = await api.put<MeResponse>('/auth/avatar', image, {
            headers: { 'Content-Type': 'image/jpeg' },
         });
         this.user = data;
         await this.fetchAvatar();
      },
      async restoreSession(): Promise<boolean> {
         if (this.isAuthenticated) {
            return true;
         }
         if (!restorePromise) {
            restorePromise = refreshSession()
               .then(async (token) => {
                  this.setToken(token);
                  await this.fetchMe();
                  return true;
               })
               .catch(() => {
                  this.clearSession();
                  return false;
               })
               .finally(() => {
                  restorePromise = null;
               });
         }
         return restorePromise;
      },
      setToken(token: string) {
         this.token = token;
         setAccessToken(token);
      },
      setTenant(tenantId: string | null) {
         this.tenantId = tenantId;
         if (tenantId) {
            localStorage.setItem(AUTH_TENANT_KEY, tenantId);
         } else {
            localStorage.removeItem(AUTH_TENANT_KEY);
         }
      },
      async logout() {
         try {
            await api.post('/auth/logout');
         } catch {
            // Сервер недоступен — локальную сессию всё равно очищаем.
         }
         this.clearSession();
      },
      clearSession() {
         if (this.avatarUrl) URL.revokeObjectURL(this.avatarUrl);
         this.avatarUrl = null;
         this.token = null;
         this.user = null;
         this.presence = 'unknown';
         this.isPlatformOperator = false;
         setAccessToken(null);
         clearSessionHint();
         this.setTenant(null);
      },
   },
});

if (import.meta.hot) {
   import.meta.hot.accept(acceptHMRUpdate(useAuthStore, import.meta.hot));
}
