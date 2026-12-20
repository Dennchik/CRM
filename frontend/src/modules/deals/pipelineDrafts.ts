import type { Pipeline, StageOutcome } from './types';

export interface PipelineDrafts {
   pipelineNames: Record<string, string>;
   stageNames: Record<string, string>;
   stageOutcomes: Record<string, StageOutcome | null>;
   newStageNames: Record<string, string>;
   newStageOutcomes: Record<string, StageOutcome | null>;
}

// Обновляем только те поля, которые пользователь не менял после предыдущей загрузки.
export function syncPipelineDrafts(pipelines: Pipeline[], previous: Pipeline[], drafts: PipelineDrafts) {
   for (const pipeline of pipelines) {
      const oldPipeline = previous.find((item) => item.id === pipeline.id);
      if (!oldPipeline || drafts.pipelineNames[pipeline.id] === oldPipeline.name) {
         drafts.pipelineNames[pipeline.id] = pipeline.name;
      }
      drafts.newStageNames[pipeline.id] ??= '';
      drafts.newStageOutcomes[pipeline.id] ??= null;
      for (const stage of pipeline.stages) {
         const oldStage = oldPipeline?.stages.find((item) => item.id === stage.id);
         if (!oldStage || drafts.stageNames[stage.id] === oldStage.name) {
            drafts.stageNames[stage.id] = stage.name;
         }
         if (!oldStage || drafts.stageOutcomes[stage.id] === oldStage.outcome) {
            drafts.stageOutcomes[stage.id] = stage.outcome;
         }
      }
   }
}
