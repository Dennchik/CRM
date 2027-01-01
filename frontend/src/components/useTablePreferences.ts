import { onBeforeUnmount, onMounted, shallowRef, watch } from 'vue';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import type { DataTableColumnPreference } from './data-table.types';

interface SharedPreference {
   version: number;
   columns: DataTableColumnPreference[] | null;
   can_manage: boolean;
}
const notificationKey = 'crystal:shared-table-preference-changed';

// Личный вариант действует до следующего общего изменения, затем пользователь может настроить его снова.
export function preferredColumns(local: DataTableColumnPreference[] | null, localVersion: number, shared: SharedPreference) {
   return local && localVersion === shared.version ? local : shared.columns;
}

export function useTablePreferences(storageKey: () => string, sharedKey: () => string | undefined, restore: (value: DataTableColumnPreference[] | null) => void) {
   const auth = useAuthStore();
   const shared = shallowRef<SharedPreference>({ version: 0, columns: null, can_manage: false });
   const saving = shallowRef(false);
   const error = shallowRef('');
   const canShare = shallowRef(false);
   const loaded = shallowRef(false);
   let request: AbortController | undefined;
   let writeRequest: AbortController | undefined;
   let timer: ReturnType<typeof setInterval> | undefined;
   const name = () => `crystal:data-table:${storageKey()}:v1`;
   function localColumns() {
      try {
         const value: unknown = JSON.parse(localStorage.getItem(name()) ?? 'null');
         return Array.isArray(value) ? value as DataTableColumnPreference[] : null;
      } catch { return null; }
   }
   function applyCurrent() {
      let version = 0;
      try { version = Number(localStorage.getItem(`${name()}:shared-version`) ?? 0); } catch { /* Хранилище может быть отключено. */ }
      restore(preferredColumns(localColumns(), version, shared.value));
   }
   async function load(reset = false) {
      request?.abort();
      const tenantId = auth.tenantId, key = sharedKey();
      if (reset) {
         shared.value = { version: 0, columns: null, can_manage: false };
         canShare.value = false; loaded.value = false; error.value = ''; applyCurrent();
      }
      if (!tenantId || !key) { loaded.value = true; return; }
      const pending = new AbortController(); request = pending;
      try {
         const { data } = await api.get<SharedPreference>(`/platform/table-preferences/${encodeURIComponent(key)}`, { signal: pending.signal, headers: { 'X-Tenant-ID': tenantId } });
         if (pending.signal.aborted) return;
         const changed = !loaded.value || data.version !== shared.value.version;
         shared.value = data; canShare.value = data.can_manage; loaded.value = true;
         if (changed) applyCurrent();
      } catch (failure) {
         if (!pending.signal.aborted) { canShare.value = false; error.value = `Общие настройки недоступны: ${extractApiError(failure)}`; }
      }
   }
   async function save(columns: DataTableColumnPreference[], forAll: boolean, expectedVersion = shared.value.version) {
      if (saving.value) return false;
      error.value = '';
      if (!forAll) {
         try {
            localStorage.setItem(name(), JSON.stringify(columns));
            localStorage.setItem(`${name()}:shared-version`, String(shared.value.version));
         } catch { /* Личный вариант продолжает действовать в открытой таблице. */ }
         restore(columns); return true;
      }
      const tenantId = auth.tenantId, key = sharedKey();
      if (!tenantId || !key || !canShare.value || !loaded.value) { error.value = 'Нет доступа к изменению общих настроек.'; return false; }
      request?.abort();
      const pending = new AbortController(); writeRequest = pending;
      const currentStorage = name();
      saving.value = true;
      try {
         const { data } = await api.put<SharedPreference>(`/platform/table-preferences/${encodeURIComponent(key)}`, { expected_version: expectedVersion, columns }, { signal: pending.signal, headers: { 'X-Tenant-ID': tenantId } });
         if (pending.signal.aborted || tenantId !== auth.tenantId || key !== sharedKey()) return false;
         shared.value = data;
         try {
            localStorage.removeItem(currentStorage);
            localStorage.removeItem(`${currentStorage}:shared-version`);
            localStorage.setItem(notificationKey, JSON.stringify({ tenantId, key, version: data.version, time: Date.now() }));
         } catch { /* Общий вариант уже сохранён на сервере. */ }
         restore(data.columns); return true;
      } catch (failure) {
         if (!pending.signal.aborted) error.value = extractApiError(failure);
         return false;
      } finally { if (writeRequest === pending) saving.value = false; }
   }
   function refresh() { if (!saving.value) void load(); }
   function storageChanged(event: StorageEvent) { if (event.key === notificationKey) refresh(); }
   watch(() => [storageKey(), sharedKey(), auth.tenantId], () => { writeRequest?.abort(); saving.value = false; void load(true); }, { immediate: true });
   onMounted(() => {
      window.addEventListener('focus', refresh);
      window.addEventListener('storage', storageChanged);
      timer = setInterval(refresh, 15000);
   });
   onBeforeUnmount(() => { request?.abort(); writeRequest?.abort(); clearInterval(timer); window.removeEventListener('focus', refresh); window.removeEventListener('storage', storageChanged); });
   return { save, canShare, saving, error, loaded, version: () => shared.value.version, restore: applyCurrent, reload: () => load() };
}
