<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import InputText from 'primevue/inputtext';
import Collapse from '@/assets/collapse';
import CustomSelect from '@/core/CustomSelect.vue';
import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useListQuery } from '@/core/useListQuery';
import type {
   Task,
   TaskList,
   TaskPriority,
   TaskStatus,
   TaskTagRef,
   TaskTemplate,
   TaskTemplateList,
} from '@/modules/tasks/types';
import {
   formatTimeSpent,
   TASK_PRIORITY_LABELS,
   TASK_PRIORITY_OPTIONS,
   TASK_STATUS_LABELS,
   TASK_STATUS_OPTIONS,
} from '@/modules/tasks/types';

type SortField =
   | 'title'
   | 'updated_at'
   | 'due_date'
   | 'creator_name'
   | 'owner_name'
   | 'project_name'
   | 'tag_name';
type BulkAction = 'in_progress' | 'done' | 'delete';
type TaskRole = 'doer' | 'helper' | 'assigner' | 'observer';
const TASK_ROLE_OPTIONS: { value: TaskRole; label: string }[] = [
   { value: 'doer', label: 'Делаю' },
   { value: 'helper', label: 'Помогаю' },
   { value: 'assigner', label: 'Поручил' },
   { value: 'observer', label: 'Наблюдаю' },
];
const WORK_STATUSES: TaskStatus[] = [
   'open',
   'in_progress',
   'review',
   'deferred',
];
const PAGE_SIZE_OPTIONS = [5, 10, 20, 50, 100].map((value) => ({
   value,
   label: String(value),
}));
const BULK_ACTION_OPTIONS: { value: BulkAction; label: string }[] = [
   { value: 'in_progress', label: 'Перевести в работу' },
   { value: 'done', label: 'Завершить' },
   { value: 'delete', label: 'Удалить' },
];

const router = useRouter();
const items = ref<Task[]>([]);
const total = ref(0);
const limit = ref(5);
const offset = ref(0);
const search = ref('');
const includeArchived = ref(false);
const statusFilters = ref<TaskStatus[]>([]);
const priorityFilter = ref<TaskPriority | null>(null);
const dueFilter = ref<'overdue' | 'soon' | null>(null);
const sortField = ref<SortField>('title');
const sortDir = ref<'asc' | 'desc'>('asc');
const SORT_DEFAULT_DIR: Record<SortField, 'asc' | 'desc'> = {
   title: 'asc',
   updated_at: 'desc',
   due_date: 'asc',
   creator_name: 'asc',
   owner_name: 'asc',
   project_name: 'asc',
   tag_name: 'asc',
};
const selectedIds = ref<string[]>([]);
const bulkAction = ref<BulkAction | null>(null);
const error = ref('');
const loading = ref(false);
const bulkBusy = ref(false);
const hasAppliedFilters = ref(false);
const searchOpen = ref(false);
const filterPanelOpen = ref(false);
const roleMenuOpen = ref(false);
const statusMenuOpen = ref(false);
const roleFieldOpen = ref(false);
const createMenuOpen = ref(false);
const createSubMenuOpen = ref(false);
const templateSearch = ref('');
const templates = ref<TaskTemplate[]>([]);
const templatesLoading = ref(false);
const templatesError = ref('');
let templateLoadSequence = 0;
let templateSearchTimer: number | undefined;
let resettingTemplateSearch = false;
let createMenuCollapse: Collapse | undefined;
let createSubmenuCollapse: Collapse | undefined;
const selectedRoles = ref<TaskRole[]>([]);
// Черновик условий фильтра: в строку поиска и в запрос попадает только после «Найти».
const draftStatuses = ref<TaskStatus[]>([]);
const draftPriority = ref<TaskPriority | null>(null);
const draftDue = ref<'overdue' | 'soon' | null>(null);
const draftRoles = ref<TaskRole[]>([]);
const selectedRoleLabels = computed(() =>
   TASK_ROLE_OPTIONS.filter((option) =>
      selectedRoles.value.includes(option.value)
   )
);
const draftRoleLabels = computed(() =>
   TASK_ROLE_OPTIONS.filter((option) => draftRoles.value.includes(option.value))
);
// Набор статусов пресета «В работе» в строке поиска показывается одним
// общим чипом, а не четырьмя токенами статусов.
const statusGroupLabel = computed(() => {
   if (statusFilters.value.length !== WORK_STATUSES.length) return null;
   return WORK_STATUSES.every((status) => statusFilters.value.includes(status))
      ? 'В работе'
      : null;
});
const roleFilterLabel = computed(() => {
   const count = selectedRoles.value.length;
   if (!count) return 'Все роли';
   const mod10 = count % 10;
   const mod100 = count % 100;
   if (mod10 === 1 && mod100 !== 11) return `${count} роль`;
   if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14))
      return `${count} роли`;
   return `${count} ролей`;
});
const pageNumber = computed(() => Math.floor(offset.value / limit.value) + 1);
const pageCount = computed(() =>
   Math.max(1, Math.ceil(total.value / limit.value))
);
const allPageSelected = computed(
   () =>
      items.value.length > 0 &&
      items.value.every((task) => selectedIds.value.includes(task.id))
);
const activityFormatter = new Intl.DateTimeFormat('ru-RU', {
   day: 'numeric',
   month: 'long',
   hour: '2-digit',
   minute: '2-digit',
});

function formatActivity(value: string) {
   return activityFormatter.format(new Date(value));
}

function initialsForName(value: string) {
   return value
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0] ?? '')
      .join('')
      .toLocaleUpperCase();
}

// Аватары сотрудников: <img> не умеет заголовок Authorization, поэтому
// картинка грузится как blob и кэшируется в object URL на время страницы.
const avatarUrls = ref<Record<string, string>>({});
const avatarAttempted = new Set<string>();

async function ensureAvatar(userId: string | null) {
   if (!userId || avatarAttempted.has(userId)) return;
   avatarAttempted.add(userId);
   try {
      const { data } = await api.get<Blob>(
         `/organizations/members/${userId}/avatar`,
         { responseType: 'blob' }
      );
      avatarUrls.value = {
         ...avatarUrls.value,
         [userId]: URL.createObjectURL(data),
      };
   } catch {
      // Аватара нет — в ячейке остаются инициалы.
   }
}

watch(items, (list) => {
   const ids = new Set<string>();
   for (const task of list) {
      if (task.owner_id) ids.add(task.owner_id);
      if (task.creator_id) ids.add(task.creator_id);
   }
   for (const id of ids) void ensureAvatar(id);
});

let loadSequence = 0;

function toggleArchived() {
   includeArchived.value = !includeArchived.value;
   offset.value = 0;
   void load();
}

async function load() {
   const request = ++loadSequence;
   loading.value = true;
   const filtered = Boolean(
      search.value ||
      statusFilters.value.length ||
      priorityFilter.value ||
      selectedRoles.value.length ||
      dueFilter.value ||
      includeArchived.value
   );
   error.value = '';
   try {
      const params = new URLSearchParams({
         limit: String(limit.value),
         offset: String(offset.value),
         sort_by: sortField.value,
         order: sortDir.value,
      });
      if (search.value) params.set('search', search.value);
      if (includeArchived.value) params.set('include_archived', 'true');
      if (priorityFilter.value) params.set('priority', priorityFilter.value);
      if (dueFilter.value) params.set('due_filter', dueFilter.value);
      statusFilters.value.forEach((status) => params.append('status', status));
      selectedRoles.value.forEach((role) => params.append('roles', role));
      const { data } = await api.get<TaskList>('/tasks', { params });
      if (request !== loadSequence) return;
      if (offset.value > 0 && data.total <= offset.value) {
         offset.value =
            Math.max(0, Math.ceil(data.total / limit.value) - 1) * limit.value;
         sync();
         return;
      }
      items.value = data.items;
      total.value = data.total;
      selectedIds.value = [];
      hasAppliedFilters.value = filtered;
   } catch (e) {
      if (request === loadSequence) error.value = extractApiError(e);
   } finally {
      if (request === loadSequence) loading.value = false;
   }
}

const { sync } = useListQuery(
   offset,
   limit,
   () => ({
      search: search.value,
      status: statusFilters.value.join(','),
      roles: selectedRoles.value.join(','),
      priority: priorityFilter.value,
      due: dueFilter.value,
      sort: sortParamForUrl(),
      dir: sortDirParamForUrl(),
      size: limit.value === 5 ? null : String(limit.value),
   }),
   (query) => {
      search.value = query.search ?? '';
      statusFilters.value = (query.status ?? '')
         .split(',')
         .filter(
            (status): status is TaskStatus => status in TASK_STATUS_LABELS
         );
      selectedRoles.value = (query.roles ?? '')
         .split(',')
         .filter((role): role is TaskRole =>
            TASK_ROLE_OPTIONS.some((option) => option.value === role)
         );
      priorityFilter.value = (query.priority as TaskPriority) || null;
      dueFilter.value =
         query.due === 'overdue' || query.due === 'soon' ? query.due : null;
      const sortValues: SortField[] = [
         'title',
         'updated_at',
         'due_date',
         'creator_name',
         'owner_name',
         'project_name',
         'tag_name',
      ];
      sortField.value = sortValues.includes(query.sort as SortField)
         ? (query.sort as SortField)
         : 'title';
      sortDir.value =
         query.dir === 'asc' || query.dir === 'desc'
            ? query.dir
            : SORT_DEFAULT_DIR[sortField.value];
      const size = Number(query.size);
      limit.value = PAGE_SIZE_OPTIONS.some((option) => option.value === size)
         ? size
         : 5;
      syncDraftFromApplied();
   },
   load
);

function syncDraftFromApplied() {
   draftStatuses.value = [...statusFilters.value];
   draftPriority.value = priorityFilter.value;
   draftDue.value = dueFilter.value;
   draftRoles.value = [...selectedRoles.value];
}

const SEARCH_WIDTH_TRANSITION_MS = 260;
let collapseSearchAfterPanel = false;

// Плавное раскрытие/сворачивание строки поиска: ширина анимируется от
// текущей к целевой (контент или место до кнопок тулбара), после перехода
// inline-ширина сбрасывается обратно к контентной.
function animateSearchWidth(open: boolean, onOpened?: () => void) {
   const area = document.querySelector<HTMLElement>('[data-task-search-root]');
   const actions = document.querySelector<HTMLElement>(
      '[data-tasks-toolbar-actions]'
   );
   const toolbar = area?.closest<HTMLElement>('.tasks__toolbar');
   if (!area || !actions || !toolbar) {
      onOpened?.();
      return;
   }
   const from = area.getBoundingClientRect().width;
   area.style.width = '';
   const areaRect = area.getBoundingClientRect();
   const actionsRect = actions.getBoundingClientRect();
   const content = areaRect.width;
   // Кнопки тулбара могли перенестись на следующую строку (узкое окно).
   const limitRight =
      actionsRect.top > areaRect.top + 4
         ? toolbar.getBoundingClientRect().right - 8
         : actionsRect.left - 8;
   const available = limitRight - areaRect.left;
   const target = open ? Math.min(780, Math.max(content, available)) : content;
   const changesWidth = Math.abs(target - from) > 1;
   const reducedMotion = window.matchMedia(
      '(prefers-reduced-motion: reduce)'
   ).matches;
   area.style.width = `${from}px`;
   void area.offsetWidth;
   area.style.width = `${target}px`;
   let finished = false;
   let timer: number | undefined;
   const finish = (event?: TransitionEvent) => {
      if (finished) return;
      if (event && (event.target !== area || event.propertyName !== 'width'))
         return;
      finished = true;
      window.clearTimeout(timer);
      // В открытом состоянии целевая ширина сохраняется до сворачивания.
      if (!open) area.style.width = '';
      area.removeEventListener('transitionend', finish);
      onOpened?.();
   };
   if (!changesWidth || reducedMotion) {
      finish();
      return;
   }
   area.addEventListener('transitionend', finish);
   timer = window.setTimeout(() => finish(), SEARCH_WIDTH_TRANSITION_MS + 20);
}

function onFilterPanelAfterLeave() {
   if (!collapseSearchAfterPanel || searchOpen.value) return;
   collapseSearchAfterPanel = false;
   animateSearchWidth(false);
}

watch(searchOpen, (open) => {
   if (open) {
      collapseSearchAfterPanel = false;
      filterPanelOpen.value = false;
      syncDraftFromApplied();
      // Панель фильтра показываем только после раскрытия строки поиска,
      // чтобы список не перестраивался во время изменения ширины.
      animateSearchWidth(true, () => {
         if (searchOpen.value) filterPanelOpen.value = true;
      });
      return;
   }
   roleFieldOpen.value = false;
   const hadPanel = filterPanelOpen.value;
   filterPanelOpen.value = false;
   // Обратный порядок: сначала панель полностью уходит, затем сворачиваем поиск.
   if (hadPanel) {
      collapseSearchAfterPanel = true;
      return;
   }
   collapseSearchAfterPanel = false;
   animateSearchWidth(false);
});

const CREATE_PANEL_GUTTER_PX = 16;

function fitCreatePanel(panel: HTMLElement | null) {
   if (!panel || panel.hidden) return;
   panel.style.left = '';
   const rect = panel.getBoundingClientRect();
   let shift = 0;
   if (rect.right > window.innerWidth - CREATE_PANEL_GUTTER_PX) {
      shift = window.innerWidth - CREATE_PANEL_GUTTER_PX - rect.right;
   }
   if (rect.left + shift < CREATE_PANEL_GUTTER_PX) {
      shift = CREATE_PANEL_GUTTER_PX - rect.left;
   }
   if (shift !== 0) panel.style.left = `${shift}px`;
}

function fitCreatePanels() {
   fitCreatePanel(
      document.querySelector<HTMLElement>('[data-task-create-menu]')
   );
   fitCreatePanel(
      document.querySelector<HTMLElement>('[data-task-create-submenu]')
   );
}

function scheduleCreatePanelFit() {
   window.requestAnimationFrame(() => {
      window.requestAnimationFrame(fitCreatePanels);
   });
}

function onViewportResize() {
   if (!createMenuOpen.value && !createSubMenuOpen.value) return;
   fitCreatePanels();
}

watch(createMenuOpen, (open) => {
   if (open) {
      createMenuCollapse?.show();
      scheduleCreatePanelFit();
      return;
   }
   createSubMenuOpen.value = false;
   createMenuCollapse?.hide();
   createSubmenuCollapse?.hide();
});

async function loadTemplates() {
   const request = ++templateLoadSequence;
   templatesLoading.value = true;
   templatesError.value = '';
   try {
      const params = new URLSearchParams({
         limit: '50',
         offset: '0',
         sort_by: 'name',
         order: 'asc',
      });
      const query = templateSearch.value.trim();
      if (query) params.set('search', query);
      const { data } = await api.get<TaskTemplateList>('/task-templates', {
         params,
      });
      if (request !== templateLoadSequence) return;
      templates.value = data.items;
   } catch (e) {
      if (request === templateLoadSequence)
         templatesError.value = extractApiError(e);
   } finally {
      if (request === templateLoadSequence) templatesLoading.value = false;
   }
}

watch(createSubMenuOpen, (open) => {
   window.clearTimeout(templateSearchTimer);
   if (!open) {
      templateLoadSequence += 1;
      templatesLoading.value = false;
      if (createMenuOpen.value) {
         createSubmenuCollapse?.hide();
         createMenuCollapse?.show();
         scheduleCreatePanelFit();
      }
      return;
   }
   if (createMenuOpen.value) {
      createMenuCollapse?.hide();
      createSubmenuCollapse?.show();
      scheduleCreatePanelFit();
   }
   if (templateSearch.value) {
      resettingTemplateSearch = true;
      templateSearch.value = '';
   }
   void loadTemplates();
});

watch(templateSearch, () => {
   if (!createSubMenuOpen.value) return;
   window.clearTimeout(templateSearchTimer);
   if (resettingTemplateSearch) {
      resettingTemplateSearch = false;
      return;
   }
   templateSearchTimer = window.setTimeout(() => void loadTemplates(), 180);
});

// Меню «Все роли» применяется сразу: открытая панель подхватывает
// его изменения в свой черновик, чтобы «Найти» не откатывал их.
watch(selectedRoles, (roles) => {
   if (searchOpen.value) draftRoles.value = [...roles];
});

function applyFilters() {
   offset.value = 0;
   sync();
}

function submitSearch() {
   statusFilters.value = [...draftStatuses.value];
   priorityFilter.value = draftPriority.value;
   dueFilter.value = draftDue.value;
   selectedRoles.value = [...draftRoles.value];
   statusMenuOpen.value = false;
   searchOpen.value = false;
   applyFilters();
}

function resetFilters() {
   search.value = '';
   statusFilters.value = [];
   priorityFilter.value = null;
   dueFilter.value = null;
   selectedRoles.value = [];
   syncDraftFromApplied();
   applyFilters();
}

function toggleDraftStatus(status: TaskStatus) {
   draftStatuses.value = draftStatuses.value.includes(status)
      ? draftStatuses.value.filter((selected) => selected !== status)
      : [...draftStatuses.value, status];
   draftDue.value = null;
}

function selectDraftPreset(
   statuses: TaskStatus[],
   due: 'overdue' | 'soon' | null = null
) {
   draftStatuses.value = [...statuses];
   draftDue.value = due;
}

function clearDraftStatus(status: TaskStatus) {
   draftStatuses.value = draftStatuses.value.filter(
      (selected) => selected !== status
   );
}

function clearDraftStatuses() {
   draftStatuses.value = [];
}

function clearStatus(status: TaskStatus) {
   statusFilters.value = statusFilters.value.filter(
      (selected) => selected !== status
   );
   draftStatuses.value = draftStatuses.value.filter(
      (selected) => selected !== status
   );
   applyFilters();
}

function clearStatusGroup() {
   statusFilters.value = [];
   draftStatuses.value = [];
   applyFilters();
}

function toggleDraftRole(role: TaskRole) {
   draftRoles.value = draftRoles.value.includes(role)
      ? draftRoles.value.filter((selected) => selected !== role)
      : [...draftRoles.value, role];
}

function clearDraftRoles() {
   draftRoles.value = [];
}

function toggleRole(role: TaskRole) {
   selectedRoles.value = selectedRoles.value.includes(role)
      ? selectedRoles.value.filter((selected) => selected !== role)
      : [...selectedRoles.value, role];
   applyFilters();
}

function resetRoles() {
   roleMenuOpen.value = false;
   if (!selectedRoles.value.length) return;
   selectedRoles.value = [];
   applyFilters();
}

function clearPriority() {
   priorityFilter.value = null;
   draftPriority.value = null;
   applyFilters();
}

function clearDue() {
   dueFilter.value = null;
   draftDue.value = null;
   applyFilters();
}

function goToCreateFull() {
   createMenuOpen.value = false;
   createSubMenuOpen.value = false;
   router.push({ name: 'task-create' });
}

function goToTemplateCreate() {
   createMenuOpen.value = false;
   createSubMenuOpen.value = false;
   router.push({ name: 'task-template-create' });
}

function goToTemplatesList() {
   createMenuOpen.value = false;
   createSubMenuOpen.value = false;
   router.push({ name: 'task-templates' });
}

function useTemplate(template: TaskTemplate) {
   createMenuOpen.value = false;
   createSubMenuOpen.value = false;
   router.push({ name: 'task-create', query: { template: template.id } });
}

function onCreateMenuEscape() {
   if (createSubMenuOpen.value) {
      createSubMenuOpen.value = false;
      return;
   }
   createMenuOpen.value = false;
}

function onSearchOutside(event: PointerEvent) {
   const target = event.target instanceof Element ? event.target : null;
   if (!target || !target.closest('[data-task-create-root]'))
      createMenuOpen.value = false;
   if (!target || !target.closest('[data-task-role-root]'))
      roleMenuOpen.value = false;
   if (!target || !target.closest('[data-task-role-field]'))
      roleFieldOpen.value = false;
   if (!searchOpen.value || !target) return;
   if (!target.closest('[data-task-status-root]')) statusMenuOpen.value = false;
   const root = document.querySelector<HTMLElement>('[data-task-search-root]');
   if (root?.contains(target)) return;
   // Меню «Все роли» не закрывает панель: её черновик подхватывает
   // мгновенные изменения ролей из меню.
   if (
      target.closest(
         '[data-select-panel], [data-task-search-toggle], [data-task-role-root]'
      )
   )
      return;
   searchOpen.value = false;
}

onMounted(() => {
   document.addEventListener('pointerdown', onSearchOutside);
   window.addEventListener('resize', onViewportResize);
   const menu = document.querySelector<HTMLElement>('[data-task-create-menu]');
   const submenu = document.querySelector<HTMLElement>(
      '[data-task-create-submenu]'
   );
   if (menu) createMenuCollapse = new Collapse(menu);
   if (submenu) createSubmenuCollapse = new Collapse(submenu);
});
onUnmounted(() => {
   document.removeEventListener('pointerdown', onSearchOutside);
   window.removeEventListener('resize', onViewportResize);
   createMenuCollapse?.destroy();
   createSubmenuCollapse?.destroy();
   window.clearTimeout(templateSearchTimer);
   templateLoadSequence += 1;
   for (const url of Object.values(avatarUrls.value)) URL.revokeObjectURL(url);
});

function isDefaultSort() {
   return sortField.value === 'title' && sortDir.value === 'asc';
}

function sortParamForUrl() {
   return isDefaultSort() ? null : sortField.value;
}

function sortDirParamForUrl() {
   return isDefaultSort() ? null : sortDir.value;
}

// Клик по активной колонке меняет направление, по новой — дефолт колонки.
function toggleSort(field: SortField) {
   const nextDir =
      sortField.value === field
         ? sortDir.value === 'asc'
            ? 'desc'
            : 'asc'
         : SORT_DEFAULT_DIR[field];
   if (sortField.value === field && sortDir.value === nextDir) return;
   sortField.value = field;
   sortDir.value = nextDir;
   offset.value = 0;
   sync();
}

function applySortPreset(field: SortField) {
   if (sortField.value === field && sortDir.value === SORT_DEFAULT_DIR[field])
      return;
   sortField.value = field;
   sortDir.value = SORT_DEFAULT_DIR[field];
   offset.value = 0;
   sync();
}

function ariaSort(field: SortField) {
   if (sortField.value !== field) return 'none';
   return sortDir.value === 'asc' ? 'ascending' : 'descending';
}

function sortIcon(field: SortField) {
   if (sortField.value !== field) return 'pi-sort-alt';
   return sortDir.value === 'asc' ? 'pi-arrow-up' : 'pi-arrow-down';
}

async function toggleTaskFlag(task: Task, flag: 'is_pinned' | 'is_muted') {
   error.value = '';
   try {
      const { data } = await api.patch<Task>(`/tasks/${task.id}`, {
         [flag]: !task[flag],
      });
      Object.assign(task, data);
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   }
}

const cellBusy = ref(false);

async function removeTag(task: Task, tagId: string) {
   cellBusy.value = true;
   try {
      const { data } = await api.delete<TaskTagRef[]>(
         `/tasks/${task.id}/tags/${tagId}`
      );
      task.tags = data;
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      cellBusy.value = false;
   }
}

function changePageSize(value: number) {
   limit.value = value;
   offset.value = 0;
   sync();
}

function prev() {
   offset.value = Math.max(0, offset.value - limit.value);
   sync();
}

function next() {
   if (offset.value + limit.value < total.value) {
      offset.value += limit.value;
      sync();
   }
}

function togglePageSelection() {
   selectedIds.value = allPageSelected.value
      ? []
      : items.value.map((task) => task.id);
}

async function applyBulkAction() {
   const action = bulkAction.value;
   const ids = [...selectedIds.value];
   if (!action || !ids.length || bulkBusy.value) return;
   if (
      action === 'delete' &&
      !(await confirmAction(`Удалить выбранные задачи (${ids.length})?`, {
         confirmLabel: 'Удалить',
         tone: 'danger',
      }))
   )
      return;
   bulkBusy.value = true;
   try {
      const results = await Promise.allSettled(
         ids.map((id) =>
            action === 'delete'
               ? api.delete(`/tasks/${id}`)
               : api.patch(`/tasks/${id}`, { status: action })
         )
      );
      const failed = results.filter(
         (result) => result.status === 'rejected'
      ).length;
      if (failed < ids.length) await load();
      if (failed)
         error.value = `Не удалось обработать ${failed} из ${ids.length} задач.`;
      else bulkAction.value = null;
   } finally {
      bulkBusy.value = false;
   }
}
</script>

<template>
   <section class="tasks">
      <div class="tasks__toolbar">
         <div class="tasks__heading">
            <h1 class="tasks__title">Мои задачи</h1>
            <button class="button button--primary" type="button" @click="toggleArchived">{{ includeArchived ? 'Скрыть архивные' : 'Показать архивные' }}</button>
            <button
               class="button tasks__pin"
               type="button"
               disabled
               title="Закрепить страницу — скоро"
               aria-label="Закрепить страницу — скоро"
            >
               <i class="icon icon-pin" aria-hidden="true"></i>
            </button>
            <div
               data-task-create-root
               class="tasks__create-group"
               @keydown.esc.stop="onCreateMenuEscape"
            >
               <button
                  class="button button--primary tasks__create"
                  type="button"
                  @click="router.push({ name: 'task-create' })"
               >
                  <i class="icon icon-plus" aria-hidden="true"></i>
                  <span>Создать</span>
               </button>
               <div class="tasks__create-more-wrap">
                  <button
                     class="button tasks__create-more"
                     type="button"
                     aria-label="Другие способы создания"
                     aria-haspopup="true"
                     :aria-expanded="createMenuOpen"
                     @click="createMenuOpen = !createMenuOpen"
                  >
                     <i class="icon icon-angle-down" aria-hidden="true"></i>
                  </button>
                  <div
                     data-task-create-menu
                     class="tasks__create-menu _collapse"
                     role="menu"
                     aria-label="Способы создания задачи"
                     hidden
                  >
                     <button
                        class="button tasks__create-menu-item"
                        type="button"
                        role="menuitem"
                        @click="goToCreateFull"
                     >
                        <span>В полной форме</span>
                     </button>
                     <button
                        class="button tasks__create-menu-item"
                        type="button"
                        role="menuitem"
                        @click="createSubMenuOpen = true"
                     >
                        <span>По шаблону</span>
                        <i class="pi pi-chevron-right" aria-hidden="true"></i>
                     </button>
                  </div>
                  <div
                     data-task-create-submenu
                     class="tasks__create-submenu _collapse"
                     aria-label="Шаблоны задач"
                     hidden
                  >
                     <InputText
                        v-model="templateSearch"
                        class="tasks__create-submenu-search"
                        placeholder="поиск"
                        aria-label="Поиск шаблонов"
                     />
                     <div
                        class="tasks__create-submenu-body"
                        role="list"
                        aria-label="Список шаблонов"
                        :aria-busy="templatesLoading"
                     >
                        <p
                           v-if="templatesLoading && !templates.length"
                           class="tasks__create-submenu-state"
                           role="status"
                        >
                           Загрузка шаблонов…
                        </p>
                        <div
                           v-else-if="templatesError"
                           class="tasks__create-submenu-state tasks__create-submenu-state--error"
                           role="alert"
                        >
                           <span>{{ templatesError }}</span>
                           <button
                              class="button tasks__create-submenu-retry"
                              type="button"
                              @click="loadTemplates"
                           >
                              <span>Повторить</span>
                           </button>
                        </div>
                        <template v-else-if="templates.length">
                           <div
                              v-for="template in templates"
                              :key="template.id"
                              class="tasks__create-template-item"
                              role="listitem"
                           >
                              <button
                                 class="button tasks__create-template"
                                 type="button"
                                 @click="useTemplate(template)"
                              >
                                 <span class="tasks__create-template-name">{{
                                    template.name
                                 }}</span>
                                 <span class="tasks__create-template-meta"
                                    >{{ template.title }} ·
                                    {{
                                       TASK_PRIORITY_LABELS[template.priority]
                                    }}
                                    · {{ TASK_STATUS_LABELS[template.status] }}
                                 </span>
                              </button>
                           </div>
                        </template>
                        <p
                           v-else
                           class="tasks__create-submenu-state"
                           role="status"
                        >
                           {{
                              templateSearch.trim()
                                 ? 'Шаблоны не найдены.'
                                 : 'Шаблонов пока нет.'
                           }}
                        </p>
                     </div>
                     <div class="tasks__create-submenu-footer">
                        <button
                           class="button tasks__create-submenu-action"
                           type="button"
                           @click="goToTemplateCreate"
                        >
                           <span class="tasks__create-submenu-plus">
                              <i class="icon icon-plus" aria-hidden="true"></i>
                           </span>
                           <span class="tasks__create-submenu-label"
                              >Создать шаблон</span
                           >
                        </button>
                        <button
                           class="button tasks__create-submenu-action"
                           type="button"
                           @click="goToTemplatesList"
                        >
                           <span class="tasks__create-submenu-label"
                              >Список всех шаблонов</span
                           >
                        </button>
                     </div>
                  </div>
               </div>
            </div>
         </div>
         <div
            data-task-role-root
            class="tasks__role-picker"
            @keydown.esc.stop="roleMenuOpen = false"
         >
            <button
               class="button tasks__roles"
               type="button"
               aria-haspopup="true"
               aria-controls="tasks-role-menu"
               :aria-expanded="roleMenuOpen"
               @click="roleMenuOpen = !roleMenuOpen"
            >
               <span>{{ roleFilterLabel }}</span>
               <i class="icon icon-angle-down" aria-hidden="true"></i>
            </button>
            <Transition name="tasks__role-menu">
               <div
                  v-if="roleMenuOpen"
                  id="tasks-role-menu"
                  class="tasks__role-menu"
                  role="group"
                  aria-label="Фильтр задач по ролям"
               >
                  <button
                     class="button tasks__role-menu-item"
                     :class="{
                        'tasks__role-menu-item--active': !selectedRoles.length,
                     }"
                     type="button"
                     :aria-pressed="!selectedRoles.length"
                     @click="resetRoles"
                  >
                     <span>Все роли</span
                     ><i
                        v-if="!selectedRoles.length"
                        class="pi pi-check"
                        aria-hidden="true"
                     ></i>
                  </button>
                  <button
                     v-for="option in TASK_ROLE_OPTIONS"
                     :key="option.value"
                     class="button tasks__role-menu-item"
                     :class="{
                        'tasks__role-menu-item--active': selectedRoles.includes(
                           option.value
                        ),
                     }"
                     type="button"
                     :aria-pressed="selectedRoles.includes(option.value)"
                     @click="toggleRole(option.value)"
                  >
                     <span>{{ option.label }}</span><i
                        v-if="selectedRoles.includes(option.value)"
                        class="pi pi-check"
                        aria-hidden="true"
                     ></i>
                  </button>
               </div>
            </Transition>
         </div>
         <div
            data-task-search-root
            class="tasks__search-area"
            :class="{ 'tasks__search-area--open': searchOpen }"
            @keydown.esc.stop="
               searchOpen = false;
               roleFieldOpen = false;
            "
         >
            <form
               class="tasks__filters"
               role="search"
               @submit.prevent="submitSearch"
            >
               <div class="tasks__filter-tokens">
                  <button
                     v-if="
                        !statusFilters.length &&
                        !selectedRoles.length &&
                        !priorityFilter &&
                        !dueFilter
                     "
                     class="button tasks__filter-chip"
                     type="button"
                     aria-controls="tasks-search-panel"
                     :aria-expanded="searchOpen"
                     @click="searchOpen = true"
                  >
                     <span>Все задачи</span>
                  </button>
                  <span v-if="statusGroupLabel" class="tasks__filter-token"
                     ><span>{{ statusGroupLabel }}</span
                     ><button
                        class="button"
                        type="button"
                        aria-label="Убрать статусы «В работе»"
                        @click="clearStatusGroup"
                     >
                        <i
                           class="icon icon-close"
                           aria-hidden="true"
                        ></i></button
                  ></span>
                  <template v-else>
                     <span
                        v-for="status in statusFilters"
                        :key="status"
                        class="tasks__filter-token"
                        ><span>{{ TASK_STATUS_LABELS[status] }}</span
                        ><button
                           class="button"
                           type="button"
                           :aria-label="`Убрать статус ${TASK_STATUS_LABELS[status]}`"
                           @click="clearStatus(status)"
                        >
                           <i
                              class="icon icon-close"
                              aria-hidden="true"
                           ></i></button
                     ></span>
                  </template>
                  <span v-if="selectedRoles.length" class="tasks__filter-token"
                     ><span>{{
                        selectedRoleLabels.map((role) => role.label).join(', ')
                     }}</span
                     ><button
                        class="button"
                        type="button"
                        aria-label="Убрать роли"
                        @click="resetRoles"
                     >
                        <i
                           class="icon icon-close"
                           aria-hidden="true"
                        ></i></button
                  ></span>
                  <span v-if="priorityFilter" class="tasks__filter-token"
                     ><span
                        >Приоритет:
                        {{ TASK_PRIORITY_LABELS[priorityFilter] }}</span
                     ><button
                        class="button"
                        type="button"
                        aria-label="Убрать приоритет"
                        @click="clearPriority"
                     >
                        <i
                           class="icon icon-close"
                           aria-hidden="true"
                        ></i></button
                  ></span>
                  <span v-if="dueFilter" class="tasks__filter-token"
                     ><span>{{
                        dueFilter === 'overdue'
                           ? 'Просрочены'
                           : 'Почти просрочены'
                     }}</span
                     ><button
                        class="button"
                        type="button"
                        aria-label="Убрать срок"
                        @click="clearDue"
                     >
                        <i
                           class="icon icon-close"
                           aria-hidden="true"
                        ></i></button
                  ></span>
               </div>
               <InputText
                  v-model="search"
                  aria-label="Поиск задач по названию"
                  placeholder="Поиск"
                  @focus="searchOpen = true"
                  @click="searchOpen = true"
               />
               <button
                  class="button tasks__search-submit"
                  type="submit"
                  aria-label="Найти задачи"
               >
                  <i class="pi pi-search" aria-hidden="true"></i>
               </button>
               <button
                  v-if="hasAppliedFilters"
                  class="button tasks__reset"
                  type="button"
                  aria-label="Сбросить фильтры"
                  @click="resetFilters"
               >
                  <i class="icon icon-close" aria-hidden="true"></i>
               </button>
            </form>
            <Transition
               name="tasks__filter-panel"
               @after-leave="onFilterPanelAfterLeave"
            >
               <div
                  v-if="filterPanelOpen"
                  id="tasks-search-panel"
                  class="tasks__filter-panel"
               >
                  <div class="tasks__filter-presets">
                     <button
                        class="button tasks__preset"
                        :class="{
                           'tasks__preset--active':
                              WORK_STATUSES.every((status) =>
                                 draftStatuses.includes(status)
                              ) &&
                              draftStatuses.length === WORK_STATUSES.length,
                        }"
                        type="button"
                        @click="selectDraftPreset([...WORK_STATUSES])"
                     >
                        <span>В работе</span>
                     </button>
                     <button
                        class="button tasks__preset"
                        :class="{
                           'tasks__preset--active':
                              draftStatuses.length === 1 &&
                              draftStatuses[0] === 'done',
                        }"
                        type="button"
                        @click="selectDraftPreset(['done'])"
                     >
                        <span>Завершены</span>
                     </button>
                     <button
                        class="button tasks__preset"
                        :class="{
                           'tasks__preset--active':
                              draftStatuses.length === 1 &&
                              draftStatuses[0] === 'deferred',
                        }"
                        type="button"
                        @click="selectDraftPreset(['deferred'])"
                     >
                        <span>Отложены</span>
                     </button>
                     <button
                        class="button tasks__preset"
                        :class="{
                           'tasks__preset--active': draftDue === 'overdue',
                        }"
                        type="button"
                        @click="selectDraftPreset([], 'overdue')"
                     >
                        <span>Просрочены</span>
                     </button>
                     <button
                        class="button tasks__preset"
                        :class="{
                           'tasks__preset--active': draftDue === 'soon',
                        }"
                        type="button"
                        @click="selectDraftPreset([], 'soon')"
                     >
                        <span>Почти просрочены</span>
                     </button>
                     <div class="tasks__preset-footer">
                        <button
                           class="button tasks__future"
                           type="button"
                           disabled
                           title="Сохранение фильтров — скоро"
                        >
                           <i class="icon icon-plus" aria-hidden="true"></i>
                           <span>Сохранить фильтр</span>
                           <i class="icon icon-angle-right"></i>
                        </button>
                        <button
                           class="button tasks__preset-settings tasks__future"
                           type="button"
                           disabled
                           title="Настройки фильтра — скоро"
                           aria-label="Настройки фильтра — скоро"
                        >
                           <i class="pi pi-cog" aria-hidden="true"></i>
                        </button>
                     </div>
                  </div>
                  <div class="tasks__filter-fields">
                     <div class="tasks__field-label">
                        Роль
                        <div class="tasks__field-row">
                           <i
                              class="icon icon-ellipsis"
                              title="Перетаскивание полей — скоро"
                              aria-hidden="true"
                           >
                           </i>
                           <div
                              data-task-role-field
                              class="tasks__role-field"
                              :class="{
                                 'tasks__role-field--open': roleFieldOpen,
                              }"
                           >
                              <div
                                 class="tasks__status-control"
                                 @click="roleFieldOpen = !roleFieldOpen"
                              >
                                 <span
                                    v-for="role in draftRoleLabels"
                                    :key="role.value"
                                    class="tasks__field-token"
                                    ><span>{{ role.label }}</span
                                    ><button
                                       class="button"
                                       type="button"
                                       :aria-label="`Убрать роль ${role.label}`"
                                       @click.stop="toggleDraftRole(role.value)"
                                    >
                                       <i
                                          class="icon icon-close"
                                          aria-hidden="true"
                                       ></i></button
                                 ></span>
                                 <span
                                    v-if="!draftRoles.length"
                                    class="tasks__status-placeholder"
                                    >Любая роль</span
                                 >
                                 <button
                                    class="button tasks__status-toggle"
                                    type="button"
                                    aria-label="Показать роли"
                                    aria-controls="tasks-role-field-options"
                                    :aria-expanded="roleFieldOpen"
                                    :class="{
                                       'tasks__status-toggle--open':
                                          roleFieldOpen,
                                    }"
                                 >
                                    <i
                                       class="icon icon-angle-down"
                                       aria-hidden="true"
                                    ></i>
                                 </button>
                              </div>
                              <Transition name="tasks__role-options">
                                 <div
                                    v-if="roleFieldOpen"
                                    id="tasks-role-field-options"
                                    class="tasks__status-options"
                                    role="group"
                                    aria-label="Роли в задачах"
                                 >
                                    <label
                                       v-for="option in TASK_ROLE_OPTIONS"
                                       :key="option.value"
                                       class="tasks__role-option"
                                       ><input
                                          type="checkbox"
                                          :checked="
                                             draftRoles.includes(option.value)
                                          "
                                          @change="
                                             toggleDraftRole(option.value)
                                          "
                                       /><span>{{ option.label }}</span></label
                                    >
                                 </div>
                              </Transition>
                           </div>
                           <button
                              class="button tasks__field-clear"
                              type="button"
                              aria-label="Сбросить роли"
                              :disabled="!draftRoles.length"
                              @click="clearDraftRoles"
                           >
                              <i class="icon icon-close" aria-hidden="true"></i>
                           </button>
                        </div>
                     </div>
                     <div class="tasks__field-label">
                        Статус
                        <div class="tasks__field-row">
                           <i
                              class="icon icon-ellipsis tasks__field-drag"
                              title="Перетаскивание полей — скоро"
                              aria-hidden="true"
                           >
                           </i>
                           <div
                              data-task-status-root
                              class="tasks__status-field"
                              :class="{
                                 'tasks__status-field--open': statusMenuOpen,
                              }"
                           >
                              <div
                                 class="tasks__status-control"
                                 @click="statusMenuOpen = !statusMenuOpen"
                              >
                                 <span
                                    v-for="status in draftStatuses"
                                    :key="status"
                                    class="tasks__field-token"
                                    ><span>{{
                                       TASK_STATUS_LABELS[status]
                                    }}</span
                                    ><button
                                       class="button"
                                       type="button"
                                       :aria-label="`Убрать статус ${TASK_STATUS_LABELS[status]}`"
                                       @click.stop="clearDraftStatus(status)"
                                    >
                                       <i
                                          class="icon icon-close"
                                          aria-hidden="true"
                                       ></i></button
                                 ></span>
                                 <span
                                    v-if="!draftStatuses.length"
                                    class="tasks__status-placeholder"
                                    >Любой статус</span
                                 >
                                 <button
                                    class="button tasks__status-toggle"
                                    type="button"
                                    aria-label="Показать статусы"
                                    aria-controls="tasks-status-options"
                                    :aria-expanded="statusMenuOpen"
                                    :class="{
                                       'tasks__status-toggle--open':
                                          statusMenuOpen,
                                    }"
                                 >
                                    <i
                                       class="icon icon-angle-down"
                                       aria-hidden="true"
                                    ></i>
                                 </button>
                              </div>
                              <Transition name="tasks__role-options">
                                 <div
                                    v-if="statusMenuOpen"
                                    id="tasks-status-options"
                                    class="tasks__status-options"
                                    role="group"
                                    aria-label="Статусы задач"
                                 >
                                    <label
                                       v-for="option in TASK_STATUS_OPTIONS"
                                       :key="option.value"
                                       class="tasks__role-option"
                                       ><input
                                          type="checkbox"
                                          :checked="
                                             draftStatuses.includes(
                                                option.value
                                             )
                                          "
                                          @change="
                                             toggleDraftStatus(option.value)
                                          "
                                       /><span>{{ option.label }}</span></label
                                    >
                                 </div>
                              </Transition>
                           </div>
                           <button
                              class="button tasks__field-clear"
                              type="button"
                              aria-label="Сбросить статусы"
                              :disabled="!draftStatuses.length"
                              @click="clearDraftStatuses"
                           >
                              <i class="icon icon-close" aria-hidden="true"></i>
                           </button>
                        </div>
                     </div>
                     <div class="tasks__field-label">
                        Приоритет
                        <CustomSelect
                           v-model="draftPriority"
                           accessible-label="Фильтр задач по приоритету"
                           :options="TASK_PRIORITY_OPTIONS"
                           placeholder="Любой приоритет"
                           show-clear
                        />
                     </div>
                     <div class="tasks__field-links">
                        <button
                           class="button tasks__future"
                           type="button"
                           disabled
                           title="Дополнительные поля — скоро"
                        >
                           <span>Добавить поле</span>
                        </button>
                        <button
                           class="button tasks__future"
                           type="button"
                           disabled
                           title="Настройки полей — скоро"
                        >
                           <span>Вернуть поля по умолчанию</span>
                        </button>
                     </div>
                     <div class="tasks__filter-actions">
                        <button
                           class="button button--primary"
                           type="button"
                           @click="submitSearch"
                        >
                           <span
                              ><i class="pi pi-search" aria-hidden="true"></i>
                              Найти</span
                           >
                        </button>
                        <button
                           class="button"
                           type="button"
                           @click="resetFilters"
                        >
                           <span>Сбросить</span>
                        </button>
                     </div>
                  </div>
               </div>
            </Transition>
         </div>
         <div data-tasks-toolbar-actions class="tasks__toolbar-actions">
            <button
               data-task-search-toggle
               class="button tasks__tool"
               type="button"
               :aria-expanded="searchOpen"
               aria-controls="tasks-search-panel"
               aria-label="Дополнительные фильтры"
               @click="searchOpen = !searchOpen"
            >
               <i class="icon icon-settings" aria-hidden="true"></i>
            </button>
            <button
               class="button tasks__tool tasks__future"
               type="button"
               disabled
               title="Быстрые действия — скоро"
               aria-label="Быстрые действия — скоро"
            >
               <i class="pi pi-bolt" aria-hidden="true"></i>
            </button>
         </div>
      </div>
      <div class="tasks__subbar">
         <div class="tasks__views" role="group" aria-label="Порядок задач">
            <button
               class="button tasks__view"
               :class="{ 'tasks__view--active': sortField === 'title' }"
               type="button"
               :aria-pressed="sortField === 'title'"
               @click="applySortPreset('title')"
            >
               <span>Список</span>
            </button>
            <button
               class="button tasks__view"
               :class="{ 'tasks__view--active': sortField === 'due_date' }"
               type="button"
               :aria-pressed="sortField === 'due_date'"
               @click="applySortPreset('due_date')"
            >
               <span>Сроки</span>
            </button>
            <button
               class="button tasks__view tasks__future"
               type="button"
               disabled
               title="Мой план — скоро"
            >
               <span>Мой план</span>
            </button>
            <button
               class="button tasks__view tasks__future"
               type="button"
               disabled
               title="Календарь — скоро"
            >
               <span>Календарь</span>
            </button>
            <button
               class="button tasks__view tasks__future"
               type="button"
               disabled
               title="Гант — скоро"
            >
               <span>Гант</span>
            </button>
         </div>
         <button
            class="button tasks__strip-button tasks__future"
            type="button"
            disabled
            title="Чаты задач — скоро"
         >
            <span>Чаты задач</span>
         </button>
         <div class="tasks__counters">
            <button
               class="button tasks__counter tasks__future"
               type="button"
               disabled
               title="Просроченные задачи — скоро"
            >
               <span><b>—</b> Просрочены</span>
            </button>
            <button
               class="button tasks__counter tasks__future"
               type="button"
               disabled
               title="Комментарии — скоро"
            >
               <span><b>—</b> Комментарии</span>
            </button>
            <button
               class="button tasks__counter tasks__future"
               type="button"
               disabled
               title="Прочитать всё — скоро"
            >
               <span>Прочитать всё</span>
            </button>
         </div>
         <div class="tasks__subbar-actions">
            <button
               class="button tasks__strip-button tasks__future"
               type="button"
               disabled
               title="Консультация — скоро"
            >
               <span>Консультация</span>
            </button>
            <button
               class="button tasks__strip-button tasks__future"
               type="button"
               disabled
               title="Роботы — скоро"
            >
               <span>Роботы</span>
            </button>
            <button
               class="button tasks__strip-button tasks__future"
               type="button"
               disabled
               title="Расширения — скоро"
            >
               <span
                  >Расширения
                  <i class="icon icon-angle-down" aria-hidden="true"></i>
               </span>
            </button>
         </div>
      </div>

      <div
         class="tasks__sheet workspace__data"
         :class="{ 'tasks__sheet--loading': loading }"
         :aria-busy="loading"
      >
         <div
            class="workspace__table-scroll"
            role="region"
            aria-label="Таблица задач, прокрутка по горизонтали"
            tabindex="0"
         >
            <table class="tasks__table">
               <thead>
                  <tr>
                     <th class="tasks__check-cell" scope="col">
                        <input
                           type="checkbox"
                           aria-label="Выбрать все задачи на странице"
                           :checked="allPageSelected"
                           :disabled="!items.length || loading || bulkBusy"
                           @change="togglePageSelection"
                        />
                        <button
                           class="button tasks__column-settings tasks__future"
                           type="button"
                           disabled
                           title="Настройка колонок — скоро"
                           aria-label="Настройка колонок — скоро"
                        >
                           <i class="icon icon-settings" aria-hidden="true"></i>
                        </button>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{ 'tasks__col--active': sortField === 'title' }"
                        :aria-sort="ariaSort('title')"
                        @click="toggleSort('title')"
                     >
                        Название
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('title')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        class="tasks__activity-col tasks__col tasks__col--sortable"
                        scope="col"
                        :class="{
                           'tasks__col--active': sortField === 'updated_at',
                        }"
                        :aria-sort="ariaSort('updated_at')"
                        @click="toggleSort('updated_at')"
                     >
                        Активность
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('updated_at')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{
                           'tasks__col--active': sortField === 'due_date',
                        }"
                        :aria-sort="ariaSort('due_date')"
                        @click="toggleSort('due_date')"
                     >
                        Крайний срок
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('due_date')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{
                           'tasks__col--active': sortField === 'creator_name',
                        }"
                        :aria-sort="ariaSort('creator_name')"
                        @click="toggleSort('creator_name')"
                     >
                        Постановщик
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('creator_name')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{
                           'tasks__col--active': sortField === 'owner_name',
                        }"
                        :aria-sort="ariaSort('owner_name')"
                        @click="toggleSort('owner_name')"
                     >
                        Исполнитель
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('owner_name')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{
                           'tasks__col--active': sortField === 'project_name',
                        }"
                        :aria-sort="ariaSort('project_name')"
                        @click="toggleSort('project_name')"
                     >
                        Проект
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('project_name')"
                           aria-hidden="true"
                        ></i>
                     </th>
                     <th
                        scope="col"
                        class="tasks__col tasks__col--sortable"
                        :class="{
                           'tasks__col--active': sortField === 'tag_name',
                        }"
                        :aria-sort="ariaSort('tag_name')"
                        @click="toggleSort('tag_name')"
                     >
                        Теги
                        <i
                           class="pi tasks__sort-icon"
                           :class="sortIcon('tag_name')"
                           aria-hidden="true"
                        ></i>
                     </th>
                  </tr>
               </thead>
               <tbody>
                  <tr v-for="task in items" :key="task.id">
                     <td class="tasks__check-cell">
                        <div class="tasks__check-icons">
                           <input
                              v-model="selectedIds"
                              type="checkbox"
                              :value="task.id"
                              :aria-label="`Выбрать задачу ${task.title}`"
                              :disabled="loading || bulkBusy || Boolean(task.archived_at)"
                           />
                           <i class="icon icon-vertical-dots"></i>
                        </div>
                     </td>
                     <td
                        class="tasks__name-cell tasks__col"
                        :class="{ 'tasks__col--active': sortField === 'title' }"
                     >
                        <div class="tasks__name-line">
                           <RouterLink
                              class="tasks__link link-underline-center"
                              :to="{
                                 name: 'task-edit',
                                 params: { id: task.id },
                              }"
                           >
                              {{ task.title }}
                           </RouterLink>
                           <small v-if="task.archived_at">В архиве</small>
                           <span
                              class="tasks__time"
                              title="Общее время выполнения задачи"
                           >
                              <i class="pi pi-play" aria-hidden="true"></i>
                              {{ formatTimeSpent(task.time_spent_minutes) }}
                           </span>
                           <button
                              class="button tasks__row-icon tasks__row-icon--pin"
                              :class="{
                                 'tasks__row-icon--on': task.is_pinned,
                              }"
                              type="button"
                              :aria-label="`${task.is_pinned ? 'Открепить' : 'Закрепить'} задачу ${task.title}`"
                              :aria-pressed="task.is_pinned"
                              :disabled="bulkBusy || Boolean(task.archived_at)"
                              @click="toggleTaskFlag(task, 'is_pinned')"
                           >
                              <i class="icon icon-pin" aria-hidden="true"></i>
                           </button>
                           <button
                              class="button tasks__row-icon tasks__row-icon--mute"
                              :class="{
                                 'tasks__row-icon--on': task.is_muted,
                              }"
                              type="button"
                              :aria-label="`${task.is_muted ? 'Включить' : 'Выключить'} уведомления о задаче ${task.title}`"
                              :aria-pressed="task.is_muted"
                              :disabled="bulkBusy || Boolean(task.archived_at)"
                              @click="toggleTaskFlag(task, 'is_muted')"
                           >
                              <i
                                 class="pi"
                                 :class="
                                    task.is_muted
                                       ? 'pi-volume-off'
                                       : 'pi-volume-up'
                                 "
                                 aria-hidden="true"
                              ></i>
                           </button>
                        </div>
                     </td>
                     <td
                        class="tasks__activity-col tasks__col"
                        :class="{
                           'tasks__col--active': sortField === 'updated_at',
                        }"
                     >
                        {{ formatActivity(task.updated_at) }}
                     </td>
                     <td
                        class="tasks__col"
                        :class="{
                           'tasks__col--active': sortField === 'due_date',
                        }"
                     >
                        <span v-if="task.due_date" class="tasks__due">{{
                           task.due_date
                        }}</span><span v-else>—</span>
                     </td>
                     <td
                        class="tasks__col"
                        :class="{
                           'tasks__col--active': sortField === 'creator_name',
                        }"
                     >
                        <span v-if="task.creator_name" class="tasks__owner">
                           <img
                              v-if="avatarUrls[task.creator_id ?? '']"
                              class="tasks__owner-avatar tasks__owner-avatar--img"
                              :src="avatarUrls[task.creator_id ?? '']"
                              alt=""
                           /><span
                              v-else
                              class="tasks__owner-avatar"
                              aria-hidden="true"
                              >{{ initialsForName(task.creator_name) }}</span
                           >{{ task.creator_name }}</span
                        ><span v-else>—</span>
                     </td>
                     <td
                        class="tasks__col"
                        :class="{
                           'tasks__col--active': sortField === 'owner_name',
                        }"
                     >
                        <span v-if="task.owner_name" class="tasks__owner">
                           <img
                              v-if="avatarUrls[task.owner_id ?? '']"
                              class="tasks__owner-avatar tasks__owner-avatar--img"
                              :src="avatarUrls[task.owner_id ?? '']"
                              alt=""
                           /><span
                              v-else
                              class="tasks__owner-avatar"
                              aria-hidden="true"
                              >{{ initialsForName(task.owner_name) }}</span
                           >{{ task.owner_name }}</span
                        ><span v-else>—</span>
                     </td>
                     <td
                        class="tasks__project-cell tasks__col"
                        :class="{
                           'tasks__col--active': sortField === 'project_name',
                        }"
                     >
                        <span v-if="task.project_name">{{
                           task.project_name
                        }}</span><span
                           v-else
                           class="tasks__project-placeholder"
                        ></span>
                        <button
                           class="button tasks__cell-add"
                           type="button"
                           :aria-label="`Назначить проект задаче ${task.title}`"
                        >
                           <i class="icon icon-plus" aria-hidden="true"></i>
                        </button>
                     </td>
                     <td class="tasks__tags-cell">
                        <div class="tasks__tags">
                           <span
                              v-for="tag in task.tags"
                              :key="tag.id"
                              class="tasks__tag"
                              ><span>{{ tag.name }}</span
                              ><button
                                 class="tasks__tag-remove"
                                 type="button"
                                 :aria-label="`Убрать тег ${tag.name}`"
                                 :disabled="cellBusy"
                                 @click="removeTag(task, tag.id)"
                              >
                                 ×
                              </button></span
                           >
                           <button
                              class="button tasks__cell-add"
                              type="button"
                              :aria-label="`Добавить тег задаче ${task.title}`"
                           >
                              <i class="icon icon-plus" aria-hidden="true"></i>
                           </button>
                        </div>
                     </td>
                  </tr>
                  <tr v-if="!items.length && !loading">
                     <td colspan="8">
                        <div
                           v-if="hasAppliedFilters"
                           class="tasks__empty-query"
                           role="status"
                        >
                           <h2 class="tasks__empty-query-title">
                              По вашему запросу ничего не найдено
                           </h2>
                           <p class="tasks__empty-query-text">
                              Попробуйте сбросить значения в фильтре или
                              изменить запрос поиска
                           </p>
                        </div>
                        <div v-else class="tasks__empty-hero" role="status">
                           <h2 class="tasks__empty-title">Создайте задачу</h2>
                           <p class="tasks__empty-text">
                              Здесь будет список задач, которые вы выполняете
                              или поручаете своим сотрудникам.
                           </p>
                        </div>
                     </td>
                  </tr>
               </tbody>
            </table>
         </div>
         <ContentPreloader
            :loading="loading"
            overlay
            :label="items.length ? 'Обновляем данные…' : 'Загрузка задач…'"
         />
         <div v-if="items.length" class="tasks__actions">
            <div class="tasks__summary">
               <span
                  >Отмечено: {{ selectedIds.length }} / {{ items.length }}</span
               >
               <span>Всего: {{ total }}</span>
               <div class="tasks__paging">
                  <button
                     class="button"
                     type="button"
                     :disabled="loading || offset === 0"
                     @click="prev"
                  >
                     <span>Назад</span>
                  </button>
                  <span>Страница {{ pageNumber }} из {{ pageCount }}</span>
                  <button
                     class="button"
                     type="button"
                     :disabled="loading || offset + limit >= total"
                     @click="next"
                  >
                     <span>Вперёд</span>
                  </button>
               </div>
               <div class="tasks__page-size">
                  <span>На странице:</span>
                  <CustomSelect
                     :model-value="limit"
                     accessible-label="Количество задач на странице"
                     :options="PAGE_SIZE_OPTIONS"
                     @update:model-value="changePageSize"
                  />
               </div>
            </div>
            <div class="tasks__bulk">
               <CustomSelect
                  v-model="bulkAction"
                  accessible-label="Действие с выбранными задачами"
                  :options="BULK_ACTION_OPTIONS"
                  placeholder="Выберите действие"
                  :disabled="!selectedIds.length || bulkBusy"
               />
               <button
                  class="button button--primary"
                  type="button"
                  :disabled="!selectedIds.length || !bulkAction || bulkBusy"
                  @click="applyBulkAction"
               >
                  <span>Применить</span>
               </button>
            </div>
         </div>
      </div>
   </section>
</template>
