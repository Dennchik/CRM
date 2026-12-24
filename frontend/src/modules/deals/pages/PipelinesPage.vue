<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import InputText from 'primevue/inputtext';
import CustomSelect from '@/core/CustomSelect.vue';

import { api, extractApiError } from '@/core/api';
import ContentPreloader from '@/core/ContentPreloader.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import { confirmAction } from '@/core/confirmation';
import type {
   Pipeline,
   PipelineList,
   StageOutcome,
} from '@/modules/deals/types';
import { STAGE_OUTCOME_OPTIONS } from '@/modules/deals/types';
import { syncPipelineDrafts } from '@/modules/deals/pipelineDrafts';

const pipelines = ref<Pipeline[]>([]);
const error = ref('');
const saving = ref(false);
const loading = ref(true);
const dataLoading = computed(() => loading.value && !saving.value);
const newPipelineName = ref('');
const pipelineNames = reactive<Record<string, string>>({});
const stageNames = reactive<Record<string, string>>({});
const stageOutcomes = reactive<Record<string, StageOutcome | null>>({});
const newStageNames = reactive<Record<string, string>>({});
const newStageOutcomes = reactive<Record<string, StageOutcome | null>>({});

const isDirty = computed(() => Boolean(newPipelineName.value.trim()) || pipelines.value.some((pipeline) =>
   pipelineNames[pipeline.id] !== pipeline.name ||
   Boolean(newStageNames[pipeline.id]?.trim()) ||
   newStageOutcomes[pipeline.id] != null ||
   pipeline.stages.some((stage) => stageNames[stage.id] !== stage.name || stageOutcomes[stage.id] !== stage.outcome)
));
useUnsavedChanges(() => isDirty.value || saving.value);

async function load() {
   error.value = '';
   loading.value = true;
   try {
      const { data } = await api.get<PipelineList>('/pipelines', {
         params: { limit: 200, sort_by: 'created_at', order: 'asc' },
      });
      const previous = pipelines.value;
      pipelines.value = data.items;
      syncPipelineDrafts(pipelines.value, previous, {
         pipelineNames, stageNames, stageOutcomes, newStageNames, newStageOutcomes,
      });
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      loading.value = false;
   }
}

onMounted(load);

async function run(action: () => Promise<unknown>) {
   error.value = '';
   saving.value = true;
   try {
      await action();
      await load();
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      saving.value = false;
   }
}

function createPipeline() {
   const name = newPipelineName.value.trim();
   if (!name) return;
   void run(async () => {
      await api.post('/pipelines', { name });
      newPipelineName.value = '';
   });
}

function renamePipeline(pipeline: Pipeline) {
   const name = pipelineNames[pipeline.id] || pipeline.name;
   void run(async () => {
      await api.patch(`/pipelines/${pipeline.id}`, { name });
      pipeline.name = name;
      pipelineNames[pipeline.id] = name;
   });
}

async function removePipeline(pipeline: Pipeline) {
   const hasDrafts = pipelineNames[pipeline.id] !== pipeline.name ||
      Boolean(newStageNames[pipeline.id]?.trim()) || newStageOutcomes[pipeline.id] != null ||
      pipeline.stages.some((stage) => stageNames[stage.id] !== stage.name || stageOutcomes[stage.id] !== stage.outcome);
   const warning = hasDrafts ? ' Несохранённые изменения будут потеряны.' : '';
   if (!await confirmAction(`Удалить воронку «${pipeline.name}»?${warning}`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
   void run(() => api.delete(`/pipelines/${pipeline.id}`));
}

function addStage(pipeline: Pipeline) {
   const name = (newStageNames[pipeline.id] ?? '').trim();
   if (!name) return;
   void run(async () => {
      await api.post(`/pipelines/${pipeline.id}/stages`, {
         name,
         outcome: newStageOutcomes[pipeline.id] ?? null,
      });
      newStageNames[pipeline.id] = '';
      newStageOutcomes[pipeline.id] = null;
   });
}

function saveStage(pipeline: Pipeline, stageId: string) {
   const name = stageNames[stageId] || 'Без названия';
   const outcome = stageOutcomes[stageId] ?? null;
   void run(async () => {
      await api.patch(`/pipelines/${pipeline.id}/stages/${stageId}`, { name, outcome });
      const stage = pipeline.stages.find((item) => item.id === stageId);
      if (stage) {
         stage.name = name;
         stage.outcome = outcome;
         stageNames[stageId] = name;
         stageOutcomes[stageId] = outcome;
      }
   });
}

async function removeStage(pipeline: Pipeline, stageId: string) {
   const stage = pipeline.stages.find((item) => item.id === stageId);
   if (!stage) return;
   const hasDrafts = stageNames[stageId] !== stage.name || stageOutcomes[stageId] !== stage.outcome;
   const warning = hasDrafts ? ' Несохранённые изменения будут потеряны.' : '';
   if (!await confirmAction(`Удалить этап «${stage.name}» воронки «${pipeline.name}»?${warning}`, { confirmLabel: 'Удалить', tone: 'danger' })) return;
   void run(() => api.delete(`/pipelines/${pipeline.id}/stages/${stageId}`));
}
</script>

<template>
   <section class="pipelines">
      <header class="pipelines__header">
         <h1 class="pipelines__title">Воронки продаж</h1>
      </header>
      <p v-if="error" role="alert" class="pipelines__error">{{ error }}</p>
      <button class="button button--primary" v-if="error" type="button" @click="load"><span>Повторить загрузку</span></button>
      <form class="pipelines__create" @submit.prevent="createPipeline">
         <InputText
            v-model="newPipelineName"
            aria-label="Название новой воронки"
            :disabled="saving"
            placeholder="Название новой воронки"
            fluid
         />
         <button class="button button--primary" type="submit" :disabled="(saving)" :aria-busy="saving"><span>Создать воронку</span> <i v-if="saving" class="pi pi-spin pi-spinner" aria-hidden="true"></i></button>
      </form>
      <p class="pipelines__hint">
         Новая воронка создаётся со стандартными этапами; этапы можно
         переименовать, удалить или добавить свои. Этапам можно назначить исход
         «Закрыта успешно» или «Закрыта без сделки» — перенос сделки на такой этап закрывает её.
      </p>
      <div
         class="workspace__data pipelines__list"
         :class="{
            'workspace__data--loading': dataLoading,
            'pipelines__list--empty': dataLoading && !pipelines.length,
         }"
         :aria-busy="dataLoading"
      >
         <article
            v-for="pipeline in pipelines"
            :key="pipeline.id"
            class="pipelines__card"
         >
            <div class="pipelines__card-header">
               <InputText
                  v-model="pipelineNames[pipeline.id]"
                  :aria-label="`Название воронки ${pipeline.name}`"
                  :disabled="saving"
                  class="pipelines__name"
               />
               <button class="button button--primary" type="button" :aria-label="`Сохранить воронку ${pipeline.name}`" :disabled="saving" @click="renamePipeline(pipeline)"><span>Сохранить</span></button>
               <button class="button button--primary" type="button" :aria-label="`Удалить воронку ${pipeline.name}`" :disabled="saving" @click="removePipeline(pipeline)"><span>Удалить</span></button>
            </div>
            <ul class="pipelines__stages">
               <li
                  v-for="stage in pipeline.stages"
                  :key="stage.id"
                  class="pipelines__stage"
               >
                  <span class="pipelines__position">{{ stage.position }}</span>
                  <InputText v-model="stageNames[stage.id]" :aria-label="`Название этапа ${stage.name} воронки ${pipeline.name}`" :disabled="saving" fluid />
                  <CustomSelect
                     v-model="stageOutcomes[stage.id]"
                     :accessible-label="`Исход этапа ${stage.name} воронки ${pipeline.name}`"
                     :disabled="saving"
                     :options="STAGE_OUTCOME_OPTIONS"
                     option-label="label"
                     option-value="value"
                     placeholder="Обычный"
                     class="pipelines__outcome"
                  />
                  <button class="button button--primary" type="button" :aria-label="`Сохранить этап ${stage.name} воронки ${pipeline.name}`" :disabled="saving" @click="saveStage(pipeline, stage.id)"><span>Сохранить</span></button>
                  <button class="button button--primary" type="button" :aria-label="`Удалить этап ${stage.name} воронки ${pipeline.name}`" :disabled="saving" @click="removeStage(pipeline, stage.id)"><span>Удалить</span></button>
               </li>
            </ul>
            <div class="pipelines__add-stage">
               <InputText
                  v-model="newStageNames[pipeline.id]"
                  :aria-label="`Название нового этапа воронки ${pipeline.name}`"
                  :disabled="saving"
                  placeholder="Новый этап"
                  fluid
               />
               <CustomSelect
                  v-model="newStageOutcomes[pipeline.id]"
                  :accessible-label="`Исход нового этапа воронки ${pipeline.name}`"
                  :disabled="saving"
                  :options="STAGE_OUTCOME_OPTIONS"
                  option-label="label"
                  option-value="value"
                  placeholder="Обычный"
                  class="pipelines__outcome"
               />
               <button class="button button--primary" type="button" :aria-label="`Добавить этап в воронку ${pipeline.name}`" :disabled="saving" @click="addStage(pipeline)"><span>Добавить этап</span></button>
            </div>
         </article>
         <ContentPreloader
            :loading="dataLoading"
            overlay
            :label="pipelines.length ? 'Обновляем данные…' : 'Загрузка воронок…'"
         />
      </div>
   </section>
</template>
