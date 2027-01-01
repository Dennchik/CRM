<script setup lang="ts">
import { ref, watch } from 'vue';
import ContentPreloader from '@/core/ContentPreloader.vue';
import EntitySelect from '@/core/EntitySelect.vue';
import DiscussionConversation from './DiscussionConversation.vue';
import ProjectEditor from './ProjectEditor.vue';
import { useProjectWorkspace } from '../useProjectWorkspace';
import { useTaskWorkspace } from '../useTaskWorkspace';
import { defaultWorkspace } from '../workspace';

const props = defineProps<{ projectId: string; active: boolean }>();
const emit = defineEmits<{ back: []; selectTask: [id: string]; changed: [] }>();
const tab = ref<'chat' | 'tasks'>('chat');
const editor = ref(false);
const title = ref('');
const attached = ref<string | null>(null);
const workspace = useProjectWorkspace(
   () => props.projectId,
   () => props.active
);
const tasks = useTaskWorkspace(
   () => ({ ...defaultWorkspace(), task_scope: 'all', task_filter: 'all' }),
   () => props.active && !!workspace.project.value,
   () => props.projectId,
   () => tab.value === 'tasks'
);
watch(
   () => props.projectId,
   () => {
      tab.value = 'chat';
      editor.value = false;
      title.value = '';
      attached.value = null;
   }
);
watch(workspace.revision, () => {
   emit('changed');
   tasks.refresh();
});
async function createTask() {
   if (await workspace.createTask(title.value)) {
      title.value = '';
      tasks.refresh();
   }
}
async function attach() {
   if (attached.value && (await workspace.attach(attached.value))) {
      attached.value = null;
      tasks.refresh();
   }
}
async function detach(id: string) {
   if (await workspace.detach(id)) tasks.refresh();
}
</script>
<template>
   <section
      class="task-workspace__detail"
      aria-label="Проект"
      :aria-busy="workspace.loading.value"
   >
      <ContentPreloader
         :loading="workspace.loading.value"
         label="Загрузка проекта…"
         overlay
      />
      <header
         v-if="workspace.project.value"
         class="task-workspace__detail-header"
      >
         <button
            class="button button--secondary task-workspace__back"
            type="button"
            @click="emit('back')"
         >
            <span>К проектам</span>
         </button>
         <span class="task-workspace__avatar" aria-hidden="true">{{
            workspace.project.value.name.slice(0, 1)
         }}</span>
         <div>
            <h2>{{ workspace.project.value.name }}</h2>
            <p>
               {{
                  workspace.project.value.archived_at
                     ? 'Архив проекта'
                     : `Задач: ${workspace.project.value.task_count}`
               }}
            </p>
         </div>
         <div
            v-if="workspace.canManage.value"
            class="workspace-project__actions"
         >
            <button
               v-if="!workspace.project.value.archived_at"
               class="button button--secondary"
               type="button"
               @click="editor = true"
            >
               <span>Изменить</span>
            </button>
            <button
               class="button button--secondary"
               type="button"
               :disabled="workspace.busy.value"
               @click="workspace.archive"
            >
               <span>{{
                  workspace.project.value.archived_at
                     ? 'Восстановить'
                     : 'В архив'
               }}</span>
            </button>
         </div>
      </header>
      <p
         v-if="workspace.error.value"
         class="task-workspace__notice"
         role="alert"
      >
         {{ workspace.error.value }}
         <button
            class="button button--secondary"
            type="button"
            @click="workspace.load()"
         >
            <span>Повторить</span>
         </button>
      </p>
      <p
         v-if="workspace.actionError.value"
         class="task-workspace__notice"
         role="alert"
      >
         {{ workspace.actionError.value }}
      </p>
      <nav
         v-if="workspace.project.value"
         class="workspace-project__tabs"
         aria-label="Разделы проекта"
      >
         <button
            v-for="item in ['chat', 'tasks'] as const"
            :key="item"
            class="button workspace-project__tab"
            :class="{ 'workspace-project__tab--active': tab === item }"
            :aria-pressed="tab === item"
            type="button"
            @click="tab = item"
         >
            <span>{{ item === 'chat' ? 'Чат' : 'Задачи' }}</span>
         </button>
      </nav>
      <div
         v-show="workspace.project.value && tab === 'chat'"
         class="task-workspace__thread"
      >
         <DiscussionConversation
            :task-id="tab === 'chat' ? (workspace.project.value?.id ?? '') : ''"
            resource="task-projects"
            :archived="!!workspace.project.value?.archived_at"
            :updated-at="workspace.project.value?.updated_at"
            @activity="emit('changed')"
         />
      </div>
      <div
         v-if="workspace.project.value && tab === 'tasks'"
         class="task-workspace__project-tasks"
      >
         <p
            v-if="workspace.project.value.description"
            class="workspace-project__description"
         >
            {{ workspace.project.value.description }}
         </p>
         <div
            v-if="
               workspace.canManage.value && !workspace.project.value.archived_at
            "
            class="workspace-project__task-actions"
         >
            <form
               class="workspace-project__inline-form"
               @submit.prevent="createTask"
            >
               <label
                  >Новая задача<input
                     v-model="title"
                     placeholder="Название задачи"
                     maxlength="200"
                     required
                     :disabled="workspace.busy.value" /></label
               ><button
                  class="button button--primary"
                  type="submit"
                  :disabled="workspace.busy.value || !title.trim()"
               >
                  <span>Создать задачу</span>
               </button>
            </form>
            <form
               class="workspace-project__inline-form"
               @submit.prevent="attach"
            >
               <EntitySelect
                  :key="projectId"
                  v-model="attached"
                  endpoint="/tasks"
                  label-field="title"
                  sort-by="title"
                  accessible-label="Существующая задача"
                  placeholder="Выберите задачу"
                  show-clear
               />
               <button
                  class="button button--secondary"
                  type="submit"
                  :disabled="workspace.busy.value || !attached"
               >
                  <span>Добавить в проект</span>
               </button>
               <p>
                  Если задача уже относится к другому проекту, она будет
                  перенесена.
               </p>
            </form>
         </div>
         <ContentPreloader
            :loading="tasks.loading.value"
            label="Загрузка задач проекта…"
         />
         <p v-if="tasks.error.value" role="alert">{{ tasks.error.value }}</p>
         <ul>
            <li
               v-for="task in tasks.rows.value"
               :key="task.id"
               class="workspace-project__task"
            >
               <button
                  class="button task-workspace__project-task"
                  type="button"
                  @click="emit('selectTask', task.id)"
               >
                  <span>{{ task.title }}</span
                  ><span v-if="task.unread_count"
                     >{{ task.unread_count }} новых</span
                  ><span>Открыть обсуждение</span>
               </button>
               <button
                  v-if="
                     workspace.canManage.value &&
                     !workspace.project.value.archived_at
                  "
                  class="button button--secondary"
                  :aria-label="`Убрать из проекта: ${task.title}`"
                  type="button"
                  :disabled="workspace.busy.value"
                  @click="detach(task.id)"
               >
                  <span>Убрать</span>
               </button>
            </li>
         </ul>
         <p v-if="!tasks.loading.value && !tasks.rows.value.length">
            В этом проекте пока нет задач.
         </p>
         <div v-if="tasks.total.value > 10" class="task-workspace__pagination">
            <button
               class="button button--secondary"
               type="button"
               :disabled="tasks.offset.value === 0 || tasks.loading.value"
               @click="tasks.page(-1)"
            >
               <span>Предыдущая</span>
            </button>
            <button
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
      <div
         v-if="!projectId && !workspace.loading.value"
         class="task-workspace__empty"
      >
         <h2>Выберите проект</h2>
         <p>Обсуждайте работу проекта и открывайте связанные задачи.</p>
      </div>
      <ProjectEditor
         v-model:visible="editor"
         :project="workspace.project.value"
         @saved="workspace.changed"
      />
   </section>
</template>
