import assert from 'node:assert/strict';
import test from 'node:test';
import { syncPipelineDrafts } from '../src/modules/deals/pipelineDrafts.ts';

const pipeline = (name, stages) => ({ id: 'pipeline', name, stages });
const stage = (id, name, outcome = null) => ({ id, name, outcome });
const emptyDrafts = () => ({
   pipelineNames: {}, stageNames: {}, stageOutcomes: {}, newStageNames: {}, newStageOutcomes: {},
});

test('загрузка заполняет черновики и учитывает новые этапы', () => {
   const drafts = emptyDrafts();
   syncPipelineDrafts([pipeline('Продажи', [stage('a', 'Первый')])], [], drafts);
   assert.equal(drafts.pipelineNames.pipeline, 'Продажи');
   assert.equal(drafts.stageNames.a, 'Первый');
   assert.equal(drafts.stageOutcomes.a, null);
   assert.equal(drafts.newStageNames.pipeline, '');
});

test('обновление сохраняет несохранённые изменения других этапов', () => {
   const old = [pipeline('Продажи', [stage('a', 'Первый'), stage('b', 'Второй')])];
   const drafts = emptyDrafts();
   syncPipelineDrafts(old, [], drafts);
   drafts.stageNames.b = 'Черновик';
   drafts.stageOutcomes.b = 'won';
   drafts.newStageNames.pipeline = 'Новый этап';
   syncPipelineDrafts([pipeline('Продажи', [stage('a', 'Изменён'), stage('b', 'С сервера')])], old, drafts);
   assert.equal(drafts.stageNames.a, 'Изменён');
   assert.equal(drafts.stageNames.b, 'Черновик');
   assert.equal(drafts.stageOutcomes.b, 'won');
   assert.equal(drafts.newStageNames.pipeline, 'Новый этап');
});

test('неизменённые поля получают новые значения сервера независимо от черновиков', () => {
   const old = [pipeline('Продажи', [stage('a', 'Этап')])];
   const drafts = emptyDrafts();
   syncPipelineDrafts(old, [], drafts);
   drafts.pipelineNames.pipeline = 'Мой черновик';
   syncPipelineDrafts([pipeline('Новое имя', [stage('a', 'Этап', 'lost')])], old, drafts);
   assert.equal(drafts.pipelineNames.pipeline, 'Мой черновик');
   assert.equal(drafts.stageOutcomes.a, 'lost');
});
