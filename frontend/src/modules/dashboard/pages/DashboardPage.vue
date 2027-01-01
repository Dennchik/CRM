<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import ContentPreloader from '@/core/ContentPreloader.vue';
import WorkspaceTools from '../components/WorkspaceTools.vue';
import WorkspaceProjectList from '../components/WorkspaceProjectList.vue';
import WorkspaceTaskList from '../components/WorkspaceTaskList.vue';
import WorkspaceTaskPanel from '../components/WorkspaceTaskPanel.vue';
import { useWorkspacePreferences } from '../useWorkspacePreferences';
import { useTaskWorkspace } from '../useTaskWorkspace';
import {
   cloneWorkspace,
   defaultWorkspace,
   type WorkspaceLayout,
   type WorkspaceProject,
} from '../workspace';
const auth = useAuthStore();
const access = useProductAccessStore();
const preferences = useWorkspacePreferences();
const view = ref(defaultWorkspace());
const project = ref<WorkspaceProject | null>(null);
watch(
   preferences.preference,
   (value) => {
      view.value = cloneWorkspace(value.layout);
   },
   { immediate: true }
);
const tools = computed(() => {
   const items: {
      key: WorkspaceLayout['tool'];
      label: string;
      icon: string;
   }[] = [
      { key: 'all', label: 'Все', icon: 'M4 10 12 3l8 7v10h-6v-6h-4v6H4Z' },
   ];
   if (access.canOpen('tasks', 'task.view')) {
      if (access.hasCapability('tasks', 'tasks.tasks'))
         items.push({
            key: 'tasks',
            label: 'Задачи',
            icon: 'M7 3h10v3h3v15H4V6h3Zm0 10 3 3 6-6',
         });
      if (access.hasCapability('tasks', 'tasks.projects'))
         items.push({
            key: 'projects',
            label: 'Проекты',
            icon: 'M3 7h7l2-3h9v16H3ZM3 10h18',
         });
   }
   return items;
});
const activeTool = computed(() =>
   tools.value.some((item) => item.key === view.value.tool)
      ? view.value.tool
      : 'all'
);
const projectMode = computed(() => activeTool.value === 'projects');
const tasks = useTaskWorkspace(
   () => ({
      ...view.value,
      task_filter: 'all',
      task_scope: projectMode.value ? 'all' : 'mine',
   }),
   () => preferences.ready.value && (!projectMode.value || !!project.value),
   () => (projectMode.value ? (project.value?.id ?? '') : '')
);
const dirty = computed(
   () => view.value.tool !== (preferences.preference.value.layout.tool ?? 'all')
);
function chooseTool(tool: WorkspaceLayout['tool']) {
   view.value.tool = tool;
   project.value = null;
   tasks.clearSelection();
}
function chooseProject(value: WorkspaceProject) {
   project.value = value;
   tasks.clearSelection();
}
watch(
   () => [auth.user?.id, auth.tenantId, auth.currentMembership?.role_code],
   () => {
      project.value = null;
   },
   { flush: 'sync' }
);
</script>
<template>
   <section
      class="task-workspace"
      :class="{
         'task-workspace--selected':
            !!tasks.selectedId.value || (projectMode && !!project),
      }"
      aria-label="Мессенджер рабочего стола"
   >
      <p
         v-if="preferences.error.value"
         class="task-workspace__notice"
         role="alert"
      >
         {{ preferences.error.value }}
         <button
            class="button button--secondary"
            type="button"
            :disabled="preferences.loading.value"
            @click="preferences.load"
         >
            <span>Загрузить сохранённое</span>
         </button>
      </p>
      <ContentPreloader
         :loading="preferences.loading.value && !preferences.ready.value"
         label="Загрузка рабочего стола…"
      />
      <div v-if="preferences.ready.value" class="task-workspace__body">
         <WorkspaceTools
            :items="tools"
            :active="activeTool"
            :dirty="dirty"
            :busy="preferences.saving.value"
            @select="chooseTool"
            @remember="preferences.save(cloneWorkspace(view))"
         />
         <WorkspaceProjectList
            v-show="projectMode"
            :active="projectMode && access.canOpen('tasks', 'task.view')"
            :selected-id="project?.id ?? ''"
            @select="chooseProject"
         />
         <WorkspaceTaskList
            v-if="!projectMode && tasks.available.value"
            :rows="tasks.rows.value"
            :selected-id="tasks.selectedId.value"
            :loading="tasks.loading.value"
            :error="tasks.error.value"
            :total="tasks.total.value"
            :offset="tasks.offset.value"
            :search="tasks.search.value"
            :can-manage="tasks.canManage.value"
            :all-tools="activeTool === 'all'"
            @select="tasks.select"
            @search="tasks.find"
            @page="tasks.page"
            @refresh="tasks.load"
         />
         <aside
            v-else-if="!projectMode"
            class="task-workspace__list task-workspace__notice"
         >
            Нет доступных диалогов.
         </aside>
         <section
            v-if="projectMode && !tasks.selectedId.value"
            class="task-workspace__detail"
            aria-label="Задачи проекта"
         >
            <header v-if="project" class="task-workspace__detail-header">
               <button
                  class="button button--secondary task-workspace__back"
                  type="button"
                  @click="project = null"
               >
                  <span>К проектам</span>
               </button>
               <div>
                  <h2>{{ project.name }}</h2>
                  <p>Задачи проекта</p>
               </div>
            </header>
            <div v-if="project" class="task-workspace__project-tasks">
               <ContentPreloader
                  :loading="tasks.loading.value"
                  label="Загрузка задач проекта…"
               />
               <p v-if="tasks.error.value" role="alert">
                  {{ tasks.error.value }}
               </p>
               <ul>
                  <li v-for="task in tasks.rows.value" :key="task.id">
                     <button
                        class="button task-workspace__project-task"
                        type="button"
                        @click="tasks.select(task.id)"
                     >
                        <span>{{ task.title }}</span
                        ><span>Открыть обсуждение</span>
                     </button>
                  </li>
               </ul>
               <p v-if="!tasks.loading.value && !tasks.rows.value.length">
                  В этом проекте пока нет задач.
               </p>
               <div
                  v-if="tasks.total.value > 10"
                  class="task-workspace__pagination"
               >
                  <button
                     class="button button--secondary"
                     type="button"
                     :disabled="tasks.offset.value === 0 || tasks.loading.value"
                     @click="tasks.page(-1)"
                  >
                     <span>Предыдущая</span></button
                  ><button
                     class="button button--secondary"
                     type="button"
                     :disabled="
                        tasks.offset.value + 10 >= tasks.total.value ||
                        tasks.loading.value
                     "
                     @click="tasks.page(1)"
                  >
                     <span>Следующая</span>
                  </button>
               </div>
            </div>
            <div v-else class="task-workspace__empty">
               <span class="task-workspace__empty-icon" aria-hidden="true"
                  >▱</span
               >
               <h2>Выберите проект</h2>
               <p>Откройте задачи проекта и их обсуждения.</p>
            </div>
         </section>
         <WorkspaceTaskPanel
            v-show="!projectMode || !!tasks.selectedId.value"
            :task="tasks.selected.value"
            :selected-id="tasks.selectedId.value"
            :loading="tasks.detailLoading.value"
            :error="tasks.detailError.value"
            :project-name="projectMode ? project?.name : undefined"
            @back="tasks.clearSelection"
            @retry="tasks.select(tasks.selectedId.value)"
            @activity="tasks.load"
         />
      </div>
   </section>
</template>
