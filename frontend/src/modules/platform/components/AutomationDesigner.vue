<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue';
import DataTable from '@/components/DataTable.vue';
import AutomationConditionResult from './AutomationConditionResult.vue';
import AutomationConditionGroup from './AutomationConditionGroup.vue';
import {
   conditionProblem,
   conditionStats,
   processConditions,
   type ConditionGroup,
} from '@/modules/platform/automationConditions';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import {
   TASK_AUTOMATION,
   type AutomationProfile,
   type AutomationLink,
} from '@/modules/platform/automationDesigner';
import type { AutomationSetting } from '@/modules/platform/composables/useTaskActivityAutomation';
import { useAutomationDesigner } from '@/modules/platform/composables/useAutomationDesigner';
import '@/scss/components/automation-designer.scss';

const props = withDefaults(
   defineProps<{
      setting: AutomationSetting | null;
      scopeKey: string;
      blocked: boolean;
      profile?: AutomationProfile;
   }>(),
   { profile: () => TASK_AUTOMATION }
);
const emit = defineEmits<{
   dirty: [value: boolean];
   updated: [value: AutomationSetting];
   busy: [value: boolean];
}>();
const state = useAutomationDesigner(
   () => props.setting,
   () => props.scopeKey,
   (value) => emit('updated', value),
   props.profile
);
const {
   draft,
   dirty,
   conflict,
   draftVersion,
   busy,
   error,
   denied,
   versions,
   total,
   page,
   loading,
   previewResult,
} = state;
watch(dirty, (value) => emit('dirty', value), {
   immediate: true,
   flush: 'sync',
});
watch(busy, (value) => emit('busy', value), { flush: 'sync' });
const auth = useAuthStore();
const storageKey = computed(
   () =>
      `automation-versions:${props.profile.path.includes('/rules/') ? props.profile.path : props.profile.key}:${auth.tenantId}:${auth.user?.id}`
);
const title = shallowRef(
      props.profile.key === 'warehouse' ? 'ПР-001' : 'Подготовить предложение'
   ),
   links = shallowRef<AutomationLink[]>(['company']);
const notice = shallowRef('');
const columns = [
   { key: 'created_at', label: 'Опубликовано' },
   { key: 'name', label: 'Название процесса' },
   { key: 'revision', label: 'Версия' },
   { key: 'actions', label: 'Действия' },
];
const conditions = computed(() => processConditions(draft.value));
const conditionError = computed(() => conditionProblem(conditions.value));
const counts = computed(() => conditionStats(conditions.value));
function updateConditions(value: ConditionGroup | null) {
   draft.value = {
      ...draft.value,
      schema_version: 2,
      title_contains: '',
      required_link: 'any',
      conditions: value,
   };
}
const targetLabels = computed(
   () =>
      previewResult.value?.target_types
         .map(
            (value) =>
               props.profile.links.find((item) => item.value === value)?.label
         )
         .join(', ') ?? ''
);
async function saveDraft() {
   if (await state.saveDraft())
      notice.value = 'Черновик сохранён. Действующий процесс не изменился.';
}
async function publish() {
   if (await state.publish())
      notice.value =
         'Новая версия опубликована. Включённость процесса сохранена.';
}
async function resetDraft() {
   if (
      !dirty.value ||
      (await confirmAction('Отменить несохранённые изменения черновика?', {
         confirmLabel: 'Отменить изменения',
      }))
   ) {
      await state.resetDraft();
      notice.value = '';
   }
}
</script>
<template>
   <section class="automation-designer" aria-label="Конструктор процесса">
      <header class="automation-designer__header">
         <div>
            <h3>Конструктор процесса</h3>
            <p>{{ profile.title }}</p>
         </div>
         <span
            >Черновик {{ draftVersion
            }}{{ dirty ? ' · Есть изменения' : '' }}</span
         >
      </header>
      <p v-if="error" class="automation-designer__error" role="alert">
         {{ error }}
      </p>
      <template v-if="!denied">
         <label class="automation-designer__field"
            >Название процесса<input
               v-model="draft.name"
               maxlength="80"
               :disabled="busy || blocked"
         /></label>
         <div class="automation-designer__flow">
            <section class="automation-designer__step">
               <h4>1. Событие</h4>
               <p>{{ profile.eventLabel }}</p>
               <small
                  >Процесс получает сохранённый факт и прямые связи
                  объекта.</small
               >
            </section>
            <section class="automation-designer__step">
               <h4>2. Условия</h4>
               <p>
                  «И» требует выполнения всех условий, «ИЛИ» — хотя бы одного.
               </p>
               <AutomationConditionGroup
                  v-if="conditions"
                  :model-value="conditions"
                  :depth="1"
                  :disabled="busy || blocked"
                  :link-options="profile.links"
                  :text-label="`Фрагмент ${profile.textLabel}`"
                  :remaining-leaves="12 - counts.leaves"
                  :remaining-nodes="24 - counts.nodes"
                  @update:model-value="updateConditions"
                  @remove="updateConditions(null)"
               />
               <template v-else
                  ><p>
                     Без дополнительных условий — подходят все новые события
                     этого сценария.
                  </p>
                  <button
                     type="button"
                     class="button"
                     :disabled="busy || blocked"
                     @click="
                        updateConditions({
                           kind: 'group',
                           operator: 'and',
                           items: [{ kind: 'title_contains', value: '' }],
                        })
                     "
                  >
                     <span>Добавить условия</span>
                  </button></template
               >
               <small
                  >Условий: {{ counts.leaves }} из 12. Не более трёх уровней
                  групп.</small
               >
               <p
                  v-if="conditionError"
                  class="automation-designer__error"
                  role="alert"
               >
                  {{ conditionError }}
               </p>
            </section>
            <section class="automation-designer__step">
               <h4>3. Действие</h4>
               <p>
                  {{
                     profile.key === 'warehouse'
                        ? 'Добавить запись каждому связанному объекту:'
                        : 'Добавить одну активность в связанные объекты:'
                  }}
               </p>
               <label
                  v-for="item in props.profile.links"
                  :key="item.value"
                  class="automation-designer__check"
                  ><input
                     v-model="draft.targets"
                     type="checkbox"
                     :value="item.value"
                     :disabled="busy || blocked"
                  />{{ item.label }}</label
               >
            </section>
         </div>
         <p v-if="conflict" class="automation-designer__error" role="alert">
            На сервере появился другой черновик. Ваш текст сохранён на странице;
            обновите черновик перед повторной записью.
         </p>
         <div class="automation-designer__actions">
            <button
               type="button"
               class="button"
               :disabled="busy || blocked"
               @click="resetDraft"
            >
               <span>Загрузить сохранённый черновик</span>
            </button>
            <button
               type="button"
               class="button"
               :disabled="
                  busy ||
                  blocked ||
                  !draft.name.trim() ||
                  !draft.targets.length ||
                  !!conditionError ||
                  conflict
               "
               @click="saveDraft"
            >
               <span>Сохранить черновик</span>
            </button>
            <button
               type="button"
               class="button button--primary"
               :disabled="
                  busy ||
                  blocked ||
                  dirty ||
                  conflict ||
                  !!conditionError ||
                  !setting?.available
               "
               @click="publish"
            >
               <span>Опубликовать версию</span>
            </button>
         </div>
         <p>
            Публикация действует для новых событий. Ожидающие сообщения прежней
            версии будут пропущены без создания активности. Черновик и его
            проверка не выполняют бизнес-действий.
         </p>
         <p v-if="notice" role="status">{{ notice }}</p>
         <form
            class="automation-designer__preview"
            @submit.prevent="state.preview(title, links)"
         >
            <h4>Проверить условия на примере</h4>
            <label class="automation-designer__field"
               >Пример {{ profile.textLabel
               }}<input
                  v-model="title"
                  :maxlength="profile.key === 'warehouse' ? 40 : 200"
                  required
                  :disabled="busy || blocked"
            /></label>
            <div class="automation-designer__actions">
               <label
                  v-for="item in props.profile.links"
                  :key="item.value"
                  class="automation-designer__check"
                  ><input
                     v-model="links"
                     type="checkbox"
                     :value="item.value"
                     :disabled="busy || blocked"
                  />{{ item.label }}</label
               >
            </div>
            <button
               type="submit"
               class="button"
               :disabled="
                  busy ||
                  blocked ||
                  !title.trim() ||
                  !draft.targets.length ||
                  !!conditionError
               "
            >
               <span>Проверить без выполнения</span>
            </button>
            <p v-if="previewResult" role="status">
               {{
                  previewResult.would_create_activity
                     ? profile.key === 'warehouse'
                        ? `Условия подходят. Запись появится у каждого доступного объекта выбранных видов: ${targetLabels}.`
                        : `Условия подходят. Активность будет связана с объектами: ${targetLabels}.`
                     : previewResult.conditions_match
                       ? 'Условия подходят, но выбранных связей в примере нет.'
                       : 'Условия не подходят: действие не выполнится.'
               }}
            </p>
            <AutomationConditionResult
               v-if="previewResult?.explanation"
               :value="previewResult.explanation"
            />
            <small
               >Это проверка примера. Наличие, архивность и организация реальных
               объектов проверяются при выполнении.</small
            >
         </form>
         <header class="automation-designer__header">
            <h4>Опубликованные версии</h4>
            <button
               type="button"
               class="button"
               :disabled="loading || busy"
               @click="state.loadVersions"
            >
               <span>Обновить версии</span>
            </button>
         </header>
         <div class="automation__table">
            <DataTable
               :rows="versions"
               :columns="columns"
               :row-key="(row) => row.id"
               :storage-key="storageKey"
               :settings-open="false"
               settings-title="Версии процесса"
               table-label="Опубликованные версии процесса"
               :loading="loading"
               :empty="!versions.length"
            >
               <template #cell-created_at="{ row }">{{
                  new Date(row.created_at).toLocaleString('ru-RU')
               }}</template>
               <template #cell-name="{ row }">{{
                  row.definition.name
               }}</template>
               <template #cell-revision="{ row }"
                  >{{ row.revision_id.slice(0, 8)
                  }}{{
                     row.revision_id === setting?.designer?.published_revision
                        ? ' · Текущая'
                        : ''
                  }}</template
               >
               <template #cell-actions="{ row }"
                  ><button
                     type="button"
                     class="button"
                     :disabled="busy || blocked"
                     @click="state.copyVersion(row.definition)"
                  >
                     <span>Взять за основу</span>
                  </button></template
               >
               <template #empty
                  >Публикаций конструктора пока нет. Прежняя включённость и
                  исходное правило сохранены.</template
               >
            </DataTable>
         </div>
         <footer class="automation-designer__actions">
            <span>Всего: {{ total }}</span
            ><button
               type="button"
               class="button"
               :disabled="loading || page <= 1"
               @click="state.turnPage(-1)"
            >
               <span>Предыдущая</span></button
            ><span>Страница {{ page }}</span
            ><button
               type="button"
               class="button"
               :disabled="loading || page * 10 >= total"
               @click="state.turnPage(1)"
            >
               <span>Следующая</span>
            </button>
         </footer>
      </template>
   </section>
</template>
