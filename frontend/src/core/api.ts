import axios from 'axios';

import { AUTH_TENANT_KEY, AUTH_TOKEN_KEY } from '@/core/constants';

export const api = axios.create({
   baseURL: '/api/v1',
});

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: () => void) {
   unauthorizedHandler = handler;
}

api.interceptors.request.use((config) => {
   const token = localStorage.getItem(AUTH_TOKEN_KEY);
   if (token) {
      config.headers.Authorization = `Bearer ${token}`;
   }

   const tenantId = localStorage.getItem(AUTH_TENANT_KEY);
   if (tenantId) {
      config.headers['X-Tenant-ID'] = tenantId;
   }

   return config;
});

api.interceptors.response.use(
   (response) => response,
   (error) => {
      const url: string = error.config?.url ?? '';
      const isAuthEndpoint = url.startsWith('/auth/login') || url.startsWith('/auth/register');
      if (axios.isAxiosError(error) && error.response?.status === 401 && !isAuthEndpoint) {
         unauthorizedHandler?.();
      }
      return Promise.reject(error);
   },
);

export function extractApiError(error: unknown): string {
   if (axios.isAxiosError(error)) {
      const data = error.response?.data as { error?: { message?: string } } | undefined;
      if (data?.error?.message) {
         return data.error.message;
      }
   }
   return 'Не удалось выполнить запрос. Попробуйте ещё раз.';
}