<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import Select from 'primevue/select';

import { api, extractApiError } from '@/core/api';
import type {
   Pipeline,
   PipelineList,
   StageOutcome,
} from '@/modules/deals/types';
import { STAGE_OUTCOME_OPTIONS } from '@/modules/deals/types';

const pipelines = ref<Pipeline[]>([]);
const error = ref('');
const saving = ref(false);
const newPipelineName = ref('');
const confirmPipelineId = ref<string | null>(null);
const confirmStageKey = ref<string | null>(null);
const pipelineNames = reactive<Record<string, string>>({});
const stageNames = reactive<Record<string, string>>({});
const stageOutcomes = reactive<Record<string, StageOutcome | null>>({});
const newStageNames = reactive<Record<string, string>>({});
const newStageOutcomes = reactive<Record<string, StageOutcome | null>>({});

function syncDrafts() {
   for (const pipeline of pipelines.value) {
      pipelineNames[pipeline.id] = pipeline.name;
      newStageNames[pipeline.id] ??= '';
      newStageOutcomes[pipeline.id] ??= null;
      for (const stage of pipeline.stages) {
         stageNames[stage.id] = stage.name;
         stageOutcomes[stage.id] = stage.outcome;
      }
   }
}

async function load() {
   error.value = '';
   try {
      const { data } = await api.get<PipelineList>('/pipelines', {
         params: { limit: 200, sort_by: 'created_at', order: 'asc' },
      });
      pipelines.value = data.items;
      syncDrafts();
   } catch (e) {
      error.value = extractApiError(e);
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
   void run(() =>
      api.patch(`/pipelines/${pipeline.id}`, {
         name: pipelineNames[pipeline.id] || pipeline.name,
      })
   );
}

function removePipeline(pipeline: Pipeline) {
   if (confirmPipelineId.value !== pipeline.id) {
      confirmPipelineId.value = pipeline.id;
      return;
   }
   confirmPipelineId.value = null;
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
   void run(() =>
      api.patch(`/pipelines/${pipeline.id}/stages/${stageId}`, {
         name: stageNames[stageId] || 'Без названия',
         outcome: stageOutcomes[stageId] ?? null,
      })
   );
}

function removeStage(pipeline: Pipeline, stageId: string) {
   const key = `${pipeline.id}:${stageId}`;
   if (confirmStageKey.value !== key) {
      confirmStageKey.value = key;
      return;
   }
   confirmStageKey.value = null;
   void run(() => api.delete(`/pipelines/${pipeline.id}/stages/${stageId}`));
}
</script>

<template>
   <section class="pipelines">
      <header class="pipelines__header">
         <h1 class="pipelines__title">Воронки продаж</h1>
      </header>
      <p v-if="error" class="pipelines__error">{{ error }}</p>
      <form class="pipelines__create" @submit.prevent="createPipeline">
         <InputText
            v-model="newPipelineName"
            placeholder="Название новой воронки"
            fluid
         />
         <Button type="submit" label="Создать воронку" :loading="saving" />
      </form>
      <p class="pipelines__hint">
         Новая воронка создаётся со стандартными этапами; этапы можно
         переименовать, удалить или добавить свои. Этапам можно назначить исход
         «Выиграна» или «Проиграна» — перенос сделки на такой этап закрывает её.
      </p>
      <article
         v-for="pipeline in pipelines"
         :key="pipeline.id"
         class="pipelines__card"
      >
         <div class="pipelines__card-header">
            <InputText
               v-model="pipelineNames[pipeline.id]"
               class="pipelines__name"
            />
            <Button
               label="Сохранить"
               severity="secondary"
               text
               :disabled="saving"
               @click="renamePipeline(pipeline)"
            />
            <Button
               :label="
                  confirmPipelineId === pipeline.id ? 'Подтвердить' : 'Удалить'
               "
               severity="danger"
               text
               :disabled="saving"
               @click="removePipeline(pipeline)"
            />
         </div>
         <ul class="pipelines__stages">
            <li
               v-for="stage in pipeline.stages"
               :key="stage.id"
               class="pipelines__stage"
            >
               <span class="pipelines__position">{{ stage.position }}</span>
               <InputText v-model="stageNames[stage.id]" fluid />
               <Select
                  v-model="stageOutcomes[stage.id]"
                  :options="STAGE_OUTCOME_OPTIONS"
                  option-label="label"
                  option-value="value"
                  class="pipelines__outcome"
               />
               <Button
                  label="Сохранить"
                  severity="secondary"
                  text
                  :disabled="saving"
                  @click="saveStage(pipeline, stage.id)"
               />
               <Button
                  :label="
                     confirmStageKey === `${pipeline.id}:${stage.id}`
                        ? 'Точно?'
                        : 'Удалить'
                  "
                  severity="danger"
                  text
                  :disabled="saving"
                  @click="removeStage(pipeline, stage.id)"
               />
            </li>
         </ul>
         <div class="pipelines__add-stage">
            <InputText
               v-model="newStageNames[pipeline.id]"
               placeholder="Новый этап"
               fluid
            />
            <Select
               v-model="newStageOutcomes[pipeline.id]"
               :options="STAGE_OUTCOME_OPTIONS"
               option-label="label"
               option-value="value"
               class="pipelines__outcome"
            />
            <Button
               label="Добавить этап"
               severity="secondary"
               :disabled="saving"
               @click="addStage(pipeline)"
            />
         </div>
      </article>
   </section>
</template>
