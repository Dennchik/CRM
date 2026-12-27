<script setup lang="ts">
import { computed, ref } from 'vue';

import { api, extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';

interface Assignment {
   id: string;
   assignment_type: 'deal_owner' | 'deal_participant' | 'task_owner' | 'task_participant';
   entity_id: string;
   assigned_user_id: string;
   role: string | null;
   entity_title: string;
   is_processed: boolean;
   new_assignee_id: string | null;
}

interface Notice {
   id: string;
   member_name: string;
   status: 'open' | 'resolved';
   created_at: string;
   resolved_at: string | null;
   assignments: Assignment[];
}

interface Member {
   user_id: string;
   full_name: string | null;
   role_code: string;
}

const authStore = useAuthStore();
const canManage = computed(() =>
   ['owner', 'admin'].includes(authStore.currentMembership?.role_code ?? '')
);
const panelOpen = ref(false);
const loading = ref(false);
const savingId = ref<string | null>(null);
const error = ref('');
const notices = ref<Notice[]>([]);
const members = ref<Member[]>([]);
const selectedAssignees = ref<Record<string, string>>({});
const pendingCount = computed(() =>
   notices.value.reduce(
      (count, notice) =>
         count + notice.assignments.filter((assignment) => !assignment.is_processed).length,
      0,
   ),
);

const assignmentLabels: Record<Assignment['assignment_type'], string> = {
   deal_owner: 'Ответственный по сделке',
   deal_participant: 'Участник сделки',
   task_owner: 'Исполнитель задачи',
   task_participant: 'Участник задачи',
};

async function loadNotices() {
   if (!canManage.value) return;
   loading.value = true;
   error.value = '';
   try {
      const [noticeResponse, memberResponse] = await Promise.all([
         api.get<Notice[]>('/organizations/membership-deactivation-notices'),
         api.get<Member[]>('/organizations/members'),
      ]);
      notices.value = noticeResponse.data;
      members.value = memberResponse.data;
   } catch (cause) {
      error.value = extractApiError(cause);
   } finally {
      loading.value = false;
   }
}

async function togglePanel() {
   panelOpen.value = !panelOpen.value;
   if (panelOpen.value) await loadNotices();
}

async function processAssignment(noticeId: string, assignment: Assignment) {
   savingId.value = assignment.id;
   error.value = '';
   try {
      const newAssigneeId = selectedAssignees.value[assignment.id] || null;
      await api.post(
         `/organizations/membership-deactivation-notices/${noticeId}/assignments/${assignment.id}/process`,
         { new_assignee_id: newAssigneeId },
      );
      await loadNotices();
   } catch (cause) {
      error.value = extractApiError(cause);
   } finally {
      savingId.value = null;
   }
}
</script>

<template>
   <div v-if="canManage" class="membership-notices">
      <button
         type="button"
         class="button quick-access__item membership-notices__trigger"
         :aria-expanded="panelOpen"
         aria-label="Уведомления о назначениях"
         title="Уведомления о назначениях"
         @click="togglePanel"
      >
         <i class="icon icon-bell" aria-hidden="true"></i>
         <span v-if="pendingCount" class="membership-notices__count">{{ pendingCount }}</span>
      </button>

      <section
         v-if="panelOpen"
         class="membership-notices__panel"
         aria-label="Назначения деактивированных сотрудников"
      >
         <header class="membership-notices__header">
            <div>
               <h2>Назначения сотрудников</h2>
               <p>Сделки и задачи, оставшиеся за деактивированными участниками</p>
            </div>
            <button
               type="button"
               class="button membership-notices__close"
               aria-label="Закрыть уведомления"
               @click="panelOpen = false"
            >×</button>
         </header>

         <p v-if="error" class="membership-notices__error" role="alert">{{ error }}</p>
         <p v-else-if="loading" class="membership-notices__empty">Загрузка уведомлений…</p>
         <p v-else-if="!notices.length" class="membership-notices__empty">
            Нет уведомлений о сохранённых назначениях.
         </p>

         <div v-else class="membership-notices__list">
            <article
               v-for="notice in notices"
               :key="notice.id"
               class="membership-notices__notice"
            >
               <div class="membership-notices__notice-heading">
                  <strong>{{ notice.member_name }}</strong>
                  <span :class="{ 'membership-notices__resolved': notice.status === 'resolved' }">
                     {{ notice.status === 'resolved' ? 'Обработано' : 'Требует обработки' }}
                  </span>
               </div>

               <div
                  v-for="assignment in notice.assignments"
                  :key="assignment.id"
                  class="membership-notices__assignment"
               >
                  <div class="membership-notices__assignment-info">
                     <strong>{{ assignment.entity_title }}</strong>
                     <span>{{ assignmentLabels[assignment.assignment_type] }}</span>
                     <small v-if="assignment.role">{{ assignment.role === 'helper' ? 'Помощник' : assignment.role === 'observer' ? 'Наблюдатель' : assignment.role === 'participant' ? 'Участник' : 'Наблюдатель' }}</small>
                  </div>
                  <div v-if="!assignment.is_processed" class="membership-notices__actions">
                     <select v-model="selectedAssignees[assignment.id]" aria-label="Новый ответственный">
                        <option value="">Снять назначение</option>
                        <option
                           v-for="member in members.filter((item) => item.user_id !== assignment.assigned_user_id)"
                           :key="member.user_id"
                           :value="member.user_id"
                        >{{ member.full_name || 'Без имени' }}</option>
                     </select>
                     <button
                        type="button"
                        class="button button--primary"
                        :disabled="savingId === assignment.id"
                        @click="processAssignment(notice.id, assignment)"
                     >{{ savingId === assignment.id ? 'Сохранение…' : 'Обработать' }}</button>
                  </div>
                  <span v-else class="membership-notices__done">
                     {{ assignment.new_assignee_id ? 'Переназначено' : 'Назначение снято' }}
                  </span>
               </div>
            </article>
         </div>
      </section>
   </div>
</template>

<style scoped>
.membership-notices {
   position: relative;
}

.membership-notices__trigger {
   position: relative;
}

.membership-notices__count {
   position: absolute;
   top: 2px;
   right: 2px;
   display: grid;
   min-width: 17px;
   height: 17px;
   padding: 0 4px;
   place-items: center;
   border-radius: 999px;
   background: var(--color-danger, #d94b4b);
   color: white;
   font-size: 10px;
   font-weight: 700;
}

.membership-notices__panel {
   position: fixed;
   z-index: 1000;
   top: 72px;
   right: 76px;
   display: flex;
   width: min(480px, calc(100vw - 32px));
   max-height: min(72vh, 680px);
   flex-direction: column;
   overflow: hidden;
   border: 1px solid var(--surface-border, #d9dee7);
   border-radius: 12px;
   background: var(--surface-card, #fff);
   box-shadow: 0 12px 40px rgb(20 30 50 / 18%);
   color: var(--text-color, #202938);
}

.membership-notices__header,
.membership-notices__notice-heading,
.membership-notices__actions {
   display: flex;
   align-items: center;
   justify-content: space-between;
   gap: 12px;
}

.membership-notices__header {
   padding: 16px;
   border-bottom: 1px solid var(--surface-border, #e5e8ee);
}

.membership-notices__header h2 {
   margin: 0;
   font-size: 15px;
}

.membership-notices__header p,
.membership-notices__assignment-info span,
.membership-notices__assignment-info small {
   display: block;
   margin: 4px 0 0;
   color: var(--text-color-secondary, #697586);
   font-size: 12px;
}

.membership-notices__close {
   font-size: 22px;
}

.membership-notices__empty,
.membership-notices__error {
   margin: 0;
   padding: 18px;
   font-size: 13px;
}

.membership-notices__error {
   color: var(--color-danger, #c33);
}

.membership-notices__list {
   overflow-y: auto;
   padding: 12px;
}

.membership-notices__notice {
   padding: 12px;
   border: 1px solid var(--surface-border, #e5e8ee);
   border-radius: 9px;
}

.membership-notices__notice + .membership-notices__notice {
   margin-top: 10px;
}

.membership-notices__notice-heading {
   margin-bottom: 8px;
   font-size: 13px;
}

.membership-notices__notice-heading span,
.membership-notices__done {
   color: var(--text-color-secondary, #697586);
   font-size: 11px;
}

.membership-notices__resolved {
   color: var(--green-600, #16834b) !important;
}

.membership-notices__assignment {
   padding: 10px 0;
   border-top: 1px solid var(--surface-border, #edf0f4);
}

.membership-notices__assignment-info strong {
   font-size: 12px;
}

.membership-notices__actions {
   margin-top: 8px;
}

.membership-notices__actions select {
   min-width: 0;
   flex: 1;
   padding: 7px 8px;
   border: 1px solid var(--surface-border, #d9dee7);
   border-radius: 6px;
   background: var(--surface-ground, #fff);
   color: inherit;
   font: inherit;
   font-size: 12px;
}

.membership-notices__actions button {
   padding: 7px 10px;
   font-size: 12px;
}
</style>
