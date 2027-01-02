import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { isAxiosError } from 'axios';
import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import {
   conditionProblem,
   processConditions,
} from '@/modules/platform/automationConditions';
import { type AutomationSetting } from './useTaskActivityAutomation';
import {
   cloneProcess,
   TASK_AUTOMATION,
   type AutomationProfile,
   type ConditionResult,
   type AutomationLink,
   type ProcessDefinition,
   type ProcessVersion,
} from '@/modules/platform/automationDesigner';

export function useAutomationDesigner(
   setting: () => AutomationSetting | null,
   sourceScope: () => string,
   updated: (value: AutomationSetting) => void,
   profile: AutomationProfile = TASK_AUTOMATION
) {
   const auth = useAuthStore();
   const automationPath = profile.path;
   const identity = computed(() =>
      auth.token &&
      auth.currentMembership?.is_active &&
      ['owner', 'admin'].includes(auth.currentMembership.role_code)
         ? `${auth.user?.id}:${auth.tenantId}:${auth.currentMembership.role_code}`
         : ''
   );
   const currentSetting = computed(() =>
      sourceScope() === identity.value ? setting() : null
   );
   const draft = ref(profile.definition()),
      draftVersion = shallowRef(0);
   const baseline = shallowRef(JSON.stringify(profile.definition()));
   const dirty = computed(() => JSON.stringify(draft.value) !== baseline.value);
   const conflict = computed(
      () =>
         (currentSetting.value?.designer?.draft_version ?? 0) !==
         draftVersion.value
   );
   const versions = shallowRef<ProcessVersion[]>([]),
      total = shallowRef(0),
      page = shallowRef(1);
   const loading = shallowRef(false),
      busy = shallowRef(false),
      error = shallowRef(''),
      denied = shallowRef(false);
   const previewResult = shallowRef<{
      explanation?: ConditionResult;
      conditions_match: boolean;
      would_create_activity: boolean;
      target_types: AutomationLink[];
   } | null>(null);
   let reader: AbortController | undefined, writer: AbortController | undefined;
   function adopt(value: AutomationSetting) {
      const definition = value.designer?.draft ?? profile.definition();
      draft.value = cloneProcess(definition);
      baseline.value = JSON.stringify(draft.value);
      draftVersion.value = value.designer?.draft_version ?? 0;
      previewResult.value = null;
   }
   watch(
      draft,
      () => {
         previewResult.value = null;
      },
      { deep: true }
   );

   async function loadVersions() {
      reader?.abort();
      if (!identity.value) return;
      const controller = new AbortController(),
         scope = identity.value;
      reader = controller;
      loading.value = true;
      error.value = '';
      try {
         const { data } = await api.get<{
            items: ProcessVersion[];
            total: number;
         }>(`${automationPath}/versions`, {
            headers: { 'X-Tenant-ID': auth.tenantId },
            signal: controller.signal,
            params: { limit: 10, offset: (page.value - 1) * 10 },
         });
         if (controller.signal.aborted || scope !== identity.value) return;
         versions.value = data.items;
         total.value = data.total;
      } catch (failure) {
         if (!controller.signal.aborted && scope === identity.value) {
            error.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403].includes(failure.response?.status ?? 0)
            ) {
               denied.value = true;
               versions.value = [];
               total.value = 0;
               draft.value = profile.definition();
               previewResult.value = null;
            }
         }
      } finally {
         if (reader === controller) loading.value = false;
      }
   }
   async function command<T>(
      suffix: string,
      method: 'get' | 'post' | 'put',
      data: object
   ): Promise<T | null> {
      if (
         !identity.value ||
         !currentSetting.value ||
         denied.value ||
         busy.value
      )
         return null;
      reader?.abort();
      loading.value = false;
      const controller = new AbortController(),
         scope = identity.value;
      writer = controller;
      busy.value = true;
      error.value = '';
      try {
         const response = await api.request<T>({
            url: suffix ? `${automationPath}/${suffix}` : automationPath,
            method,
            ...(method === 'get' ? {} : { data }),
            headers: { 'X-Tenant-ID': auth.tenantId },
            signal: controller.signal,
         });
         return !controller.signal.aborted && scope === identity.value
            ? response.data
            : null;
      } catch (failure) {
         if (!controller.signal.aborted && scope === identity.value) {
            error.value = extractApiError(failure);
            if (
               isAxiosError(failure) &&
               [401, 403].includes(failure.response?.status ?? 0)
            ) {
               denied.value = true;
               versions.value = [];
               draft.value = profile.definition();
               previewResult.value = null;
            }
         }
         return null;
      } finally {
         if (writer === controller) busy.value = false;
      }
   }
   async function saveDraft() {
      if (conditionProblem(processConditions(draft.value))) return false;
      const result = await command<AutomationSetting>('draft', 'put', {
         expected_draft_version: draftVersion.value,
         definition: cloneProcess(draft.value),
      });
      if (result) {
         adopt(result);
         updated(result);
      }
      return !!result;
   }
   async function publish() {
      if (dirty.value || conflict.value || !currentSetting.value?.available)
         return false;
      const result = await command<AutomationSetting>('publish', 'post', {
         expected_draft_version: draftVersion.value,
         expected_configuration_version: currentSetting.value?.version ?? null,
      });
      if (result) {
         adopt(result);
         updated(result);
         page.value = 1;
         await loadVersions();
      }
      return !!result;
   }
   async function preview(title: string, links: AutomationLink[]) {
      if (conditionProblem(processConditions(draft.value))) return;
      previewResult.value = await command('preview', 'post', {
         definition: cloneProcess(draft.value),
         title,
         links,
      });
   }
   function copyVersion(definition: ProcessDefinition) {
      draft.value = cloneProcess(definition);
      previewResult.value = null;
   }
   async function resetDraft() {
      const value = await command<AutomationSetting>('', 'get', {});
      if (value) {
         adopt(value);
         updated(value);
      }
   }
   function turnPage(delta: number) {
      const next = page.value + delta;
      if (next < 1 || (next - 1) * 10 >= total.value || loading.value) return;
      page.value = next;
      void loadVersions();
   }
   watch(
      identity,
      () => {
         reader?.abort();
         writer?.abort();
         busy.value = false;
         loading.value = false;
         denied.value = false;
         draft.value = profile.definition();
         baseline.value = JSON.stringify(draft.value);
         draftVersion.value = 0;
         versions.value = [];
         total.value = 0;
         page.value = 1;
         previewResult.value = null;
         error.value = '';
         void loadVersions();
      },
      { immediate: true, flush: 'sync' }
   );
   watch(
      () => [
         identity.value,
         sourceScope(),
         currentSetting.value?.designer?.draft_version,
      ],
      () => {
         const value = currentSetting.value;
         if (value && !dirty.value) adopt(value);
      },
      { immediate: true }
   );
   onScopeDispose(() => {
      reader?.abort();
      writer?.abort();
   });
   return {
      draft,
      draftVersion,
      dirty,
      conflict,
      versions,
      total,
      page,
      loading,
      busy,
      error,
      denied,
      previewResult,
      saveDraft,
      publish,
      preview,
      resetDraft,
      copyVersion,
      loadVersions,
      turnPage,
   };
}
