<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import { useProductAccessStore } from '@/modules/platform/productAccess';
import ContentPreloader from '@/core/ContentPreloader.vue';
import WorkspaceTools from '../components/WorkspaceTools.vue';
import ChatEditor from '../components/ChatEditor.vue';
import WorkspaceChatPanel from '../components/WorkspaceChatPanel.vue';
import { useChatWorkspace } from '../useChatWorkspace';
import WorkspaceProjectList from '../components/WorkspaceProjectList.vue';
import WorkspaceProjectPanel from '../components/WorkspaceProjectPanel.vue';
import WorkspaceTaskList from '../components/WorkspaceTaskList.vue';
import WorkspaceTaskPanel from '../components/WorkspaceTaskPanel.vue';
import { useWorkspacePreferences } from '../useWorkspacePreferences';
import { useTaskWorkspace } from '../useTaskWorkspace';
import { useDiscussionIndex } from '../useDiscussionIndex';
import {
   cloneWorkspace,
   defaultWorkspace,
   type WorkspaceLayout,
   type WorkspaceProject,
} from '../workspace';
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const access = useProductAccessStore();
const preferences = useWorkspacePreferences();
const view = ref(defaultWorkspace());
const project = ref<WorkspaceProject | null>(null);
const selectedChat = ref('');
const creatingChat = ref(false);
let preferenceIdentity = preferences.identity.value;
watch(
   preferences.preference,
   (value, previous) => {
      const currentTool = view.value.tool;
      const keepTool =
         preferenceIdentity === preferences.identity.value &&
         previous?.layout.tool === value.layout.tool;
      view.value = cloneWorkspace(value.layout);
      if (keepTool) view.value.tool = currentTool;
      preferenceIdentity = preferences.identity.value;
      if (route.query.tool === 'projects') view.value.tool = 'projects';
      else if (route.query.tool === 'all') view.value.tool = 'all';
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
   if (access.canOpen('messenger', 'messenger.view'))
      items.splice(1, 0, {
         key: 'chats',
         label: 'Чаты',
         icon: 'M3 4h18v13H9l-6 4Z',
      });
   if (access.hasCapability('messenger', 'messenger.channels'))
      items.splice(2, 0, {
         key: 'channels',
         label: 'Каналы',
         icon: 'M3 9h4l13-5v16L7 15H3ZM7 15l2 6h4l-2-5',
      });
   return items;
});
const activeTool = computed(() =>
   tools.value.some((item) => item.key === view.value.tool)
      ? view.value.tool
      : 'all'
);
const chats = useChatWorkspace(
   () => activeTool.value === 'chats' || activeTool.value === 'channels',
   () => selectedChat.value,
   () => activeTool.value === 'channels'
);
const projectMode = computed(() => activeTool.value === 'projects');
const projectChat = computed(() =>
   access.hasCapability('tasks', 'tasks.project_chat')
);
const projectRefresh = ref(0);
const selectedKind = ref<'task' | 'project' | 'direct' | 'group' | 'channel'>(
   'task'
);
const showProject = computed(
   () =>
      projectMode.value ||
      (activeTool.value === 'all' &&
         selectedKind.value === 'project' &&
         !!project.value)
);
const discussions = useDiscussionIndex(
   () => activeTool.value === 'all' && preferences.ready.value
);
const tasks = useTaskWorkspace(
   () => ({
      ...view.value,
      task_filter: 'all',
      task_scope: projectMode.value ? 'all' : 'mine',
   }),
   () => preferences.ready.value && (!projectMode.value || !!project.value),
   () => (projectMode.value ? (project.value?.id ?? '') : ''),
   () =>
      activeTool.value !== 'chats' &&
      activeTool.value !== 'channels' &&
      (activeTool.value !== 'all' || !discussions.available.value) &&
      (!projectMode.value || !projectChat.value)
);
const dirty = computed(
   () => view.value.tool !== (preferences.preference.value.layout.tool ?? 'all')
);
function chooseTool(tool: WorkspaceLayout['tool']) {
   creatingChat.value = false;
   view.value.tool = tool;
   selectedChat.value = '';
   if (route.query.tool !== tool)
      void router.replace({ query: { ...route.query, tool } });
   project.value = null;
   selectedKind.value = 'task';
   tasks.clearSelection();
}
watch(
   () => [preferences.ready.value, activeTool.value] as const,
   ([ready, tool]) => {
      if (ready && !route.query.tool)
         void router.replace({ query: { ...route.query, tool } });
   },
   { immediate: true }
);
watch(
   () => route.query.tool,
   (tool) => {
      if (
         tool === 'all' ||
         tool === 'projects' ||
         tool === 'chats' ||
         tool === 'channels'
      )
         chooseTool(tool);
   },
   { immediate: true }
);
function chooseProject(value: WorkspaceProject) {
   project.value = value;
   tasks.clearSelection();
}
function openDiscussion(
   id: string,
   kind: 'task' | 'project' | 'direct' | 'group' | 'channel'
) {
   selectedChat.value = '';
   if (kind === 'direct' || kind === 'group' || kind === 'channel') {
      project.value = null;
      tasks.clearSelection();
      selectedKind.value = kind;
      selectedChat.value = id;
      return;
   }
   selectedKind.value = kind;
   if (kind === 'task') {
      project.value = null;
      void tasks.select(id);
      return;
   }
   tasks.clearSelection();
   const row = discussions.rows.value.find(
      (item) => item.id === id && item.kind === kind
   );
   if (row)
      project.value = {
         id: row.id,
         name: row.title,
         updated_at: row.updated_at,
         task_count: 0,
      };
}
async function createChat(
   kind: 'direct' | 'group' | 'channel',
   name: string,
   members: string[]
) {
   const result = await chats.command(
      kind === 'direct' ? '/direct' : kind === 'channel' ? '' : '/groups',
      'post',
      kind === 'direct'
         ? { user_id: members[0] }
         : { name, member_ids: members },
      kind === 'channel' ? 'channels' : 'chats'
   );
   if (result && result !== true) {
      creatingChat.value = false;
      chooseTool(kind === 'channel' ? 'channels' : 'chats');
      chats.find('');
      chats.chooseFilter('all');
      selectedChat.value = result.id;
      activity();
   }
}
async function chatCommand(
   path: string,
   method: 'post' | 'put' | 'patch' | 'delete',
   data?: unknown,
   resource: 'chats' | 'channels' = 'chats'
) {
   const id = selectedChat.value;
   const result = await chats.command(path, method, data, resource);
   if (result) {
      if (path.endsWith('/leave') && selectedChat.value === id)
         selectedChat.value = '';
      activity();
   }
}
function activity() {
   void chats.load(true);
   tasks.refresh();
   discussions.refresh();
   projectRefresh.value++;
}
function backProject() {
   project.value = null;
   selectedKind.value = 'task';
}
watch(
   () => [auth.user?.id, auth.tenantId, auth.currentMembership?.role_code],
   () => {
      project.value = null;
      selectedChat.value = '';
      creatingChat.value = false;
   },
   { flush: 'sync' }
);
</script>
<template>
   <section
      class="task-workspace"
      :class="{
         'task-workspace--selected':
            !!selectedChat ||
            !!tasks.selectedId.value ||
            (showProject && !!project),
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
            :refresh-key="projectRefresh"
            @select="chooseProject"
         />
         <WorkspaceTaskList
            v-if="
               (activeTool === 'chats' || activeTool === 'channels') &&
               chats.available.value
            "
            :channel-mode="activeTool === 'channels'"
            :rows="chats.rows.value"
            :selected-id="selectedChat"
            :loading="chats.loading.value"
            :error="chats.error.value"
            :total="chats.total.value"
            :offset="chats.offset.value"
            :search="chats.search.value"
            :filter="chats.filter.value"
            :attention-available="true"
            :can-manage="false"
            all-tools
            @select="
               (id) => {
                  selectedChat = id;
               }
            "
            @search="chats.find"
            @page="chats.page"
            @filter="chats.chooseFilter"
            @refresh="chats.load()"
         >
            <template #create
               ><button
                  v-if="chats.canCreate.value"
                  class="button button--primary task-workspace__create"
                  type="button"
                  :aria-label="
                     activeTool === 'channels' ? 'Создать канал' : 'Создать чат'
                  "
                  @click="creatingChat = true"
               >
                  <span>+</span>
               </button></template
            >
            <template #toolbar
               ><label class="chat-panel__archive"
                  ><input
                     v-model="chats.includeArchived.value"
                     type="checkbox"
                  />Показать скрытые</label
               ></template
            >
         </WorkspaceTaskList>
         <WorkspaceTaskList
            v-else-if="activeTool === 'all' && discussions.available.value"
            :rows="discussions.rows.value"
            :selected-id="
               selectedChat ||
               (selectedKind === 'project'
                  ? (project?.id ?? '')
                  : tasks.selectedId.value)
            "
            :loading="discussions.loading.value"
            :error="discussions.error.value"
            :total="discussions.total.value"
            :offset="discussions.offset.value"
            :search="discussions.search.value"
            :filter="discussions.filter.value"
            :attention-available="true"
            :can-manage="tasks.canManage.value"
            all-tools
            @select="openDiscussion"
            @search="discussions.find"
            @page="discussions.page"
            @filter="discussions.chooseFilter"
            @refresh="discussions.load()"
         />
         <WorkspaceTaskList
            v-else-if="!projectMode && tasks.available.value"
            :rows="tasks.rows.value"
            :selected-id="tasks.selectedId.value"
            :loading="tasks.loading.value"
            :error="tasks.error.value"
            :total="tasks.total.value"
            :offset="tasks.offset.value"
            :search="tasks.search.value"
            :filter="tasks.conversationFilter.value"
            :attention-available="tasks.attentionAvailable.value"
            :can-manage="tasks.canManage.value"
            :all-tools="activeTool === 'all'"
            @select="tasks.select"
            @search="tasks.find"
            @page="tasks.page"
            @refresh="tasks.load"
            @filter="tasks.filter"
         />
         <aside
            v-else-if="!projectMode"
            class="task-workspace__list task-workspace__notice"
         >
            Нет доступных диалогов.
         </aside>
         <section
            v-if="projectMode && !tasks.selectedId.value && !projectChat"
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
                        <span>{{ task.title }}</span>
                        <span
                           v-if="task.unread_count"
                           :aria-label="`Непрочитанных записей: ${task.unread_count}`"
                           >{{ task.unread_count }} новых</span
                        >
                        <span
                           v-if="task.mention_count"
                           :aria-label="`Непрочитанных упоминаний: ${task.mention_count}`"
                           >@ {{ task.mention_count }}</span
                        >
                        <span>Открыть обсуждение</span>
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
         <WorkspaceProjectPanel
            v-show="showProject && !tasks.selectedId.value && projectChat"
            :project-id="project?.id ?? ''"
            :active="showProject && !tasks.selectedId.value && projectChat"
            @back="backProject"
            @select-task="tasks.select"
            @changed="activity"
         />
         <WorkspaceChatPanel
            :channel-mode="activeTool === 'channels'"
            v-if="
               selectedChat ||
               activeTool === 'chats' ||
               activeTool === 'channels'
            "
            :chat="chats.chat.value"
            :members="chats.members.value"
            :loading="chats.detailLoading.value"
            :error="chats.detailError.value"
            :busy="chats.busy.value"
            :command-error="chats.commandError.value"
            :can-write="chats.canCreate.value"
            @back="selectedChat = ''"
            @retry="chats.detail"
            @command="chatCommand"
            @activity="activity"
         />
         <WorkspaceTaskPanel
            :all-tools="activeTool === 'all'"
            v-show="
               !selectedChat &&
               activeTool !== 'chats' &&
               activeTool !== 'channels' &&
               (!showProject || !!tasks.selectedId.value)
            "
            :task="tasks.selected.value"
            :selected-id="tasks.selectedId.value"
            :loading="tasks.detailLoading.value"
            :error="tasks.detailError.value"
            :project-name="showProject ? project?.name : undefined"
            @back="tasks.clearSelection"
            @retry="tasks.select(tasks.selectedId.value)"
            @activity="activity"
         />
      </div>
      <ChatEditor
         :channel="activeTool === 'channels'"
         :open="creatingChat"
         :busy="chats.busy.value"
         :error="chats.commandError.value"
         @close="creatingChat = false"
         @create="createChat"
      />
   </section>
</template>
