import axios from 'axios';

import { AUTH_TENANT_KEY, SESSION_HINT_COOKIE } from '@/core/constants';

export const api = axios.create({
   baseURL: '/api/v1',
});

let accessToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;
let refreshPromise: Promise<string> | null = null;
const retriedRequests = new WeakSet<object>();

export function setAccessToken(token: string | null) {
   accessToken = token;
}

export function setUnauthorizedHandler(handler: () => void) {
   unauthorizedHandler = handler;
}

export function hasSessionHint(): boolean {
   return document.cookie.split('; ').some((cookie) => cookie.startsWith(`${SESSION_HINT_COOKIE}=`));
}

export function clearSessionHint(): void {
   document.cookie = `${SESSION_HINT_COOKIE}=; Max-Age=0; path=/`;
}

export function refreshSession(): Promise<string> {
   // Без метки сессии refresh заведомо лишний (гость или недавний выход).
   if (!hasSessionHint()) {
      return Promise.reject(new Error('Сессия отсутствует.'));
   }
   if (!refreshPromise) {
      refreshPromise = api
         .post<{ access_token: string }>('/auth/refresh')
         .then(({ data }) => {
            setAccessToken(data.access_token);
            return data.access_token;
         })
         .finally(() => {
            refreshPromise = null;
         });
   }
   return refreshPromise;
}

api.interceptors.request.use((config) => {
   if (accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
   }

   const tenantId = localStorage.getItem(AUTH_TENANT_KEY);
   if (tenantId && !config.headers.has('X-Tenant-ID')) {
      config.headers['X-Tenant-ID'] = tenantId;
   }

   const url = config.url ?? '';
   if (url.startsWith('/auth/refresh') || url.startsWith('/auth/logout')) {
      config.headers['X-Requested-With'] = 'XMLHttpRequest';
   }

   return config;
});

api.interceptors.response.use(
   (response) => response,
   (error) => {
      const url: string = error.config?.url ?? '';
      const isAuthEndpoint =
         url.startsWith('/auth/login') ||
         url.startsWith('/auth/register') ||
         url.startsWith('/auth/refresh');
      const config = error.config;
      if (
         axios.isAxiosError(error) &&
         error.response?.status === 401 &&
         !isAuthEndpoint &&
         config &&
         !retriedRequests.has(config)
      ) {
         retriedRequests.add(config);
         return refreshSession().then(
            (token) => {
               config.headers.Authorization = `Bearer ${token}`;
               return api.request(config);
            },
            () => {
               unauthorizedHandler?.();
               return Promise.reject(error);
            },
         );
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
