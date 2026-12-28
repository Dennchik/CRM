import { api } from '@/core/api';

import type {
   EntityReference,
   ProductRelationship,
   RelationshipDefinition,
   RelationshipList,
   RelationshipLifecycleHistory,
   RelationshipPolicy,
} from './types';

export async function getRelationships(
   reference: EntityReference,
): Promise<RelationshipList> {
   const { data } = await api.get<RelationshipList>('/relationships', {
      params: {
         ...reference,
         direction: 'both',
         limit: 100,
         offset: 0,
      },
   });
   return data;
}

export async function getRelationshipDefinitions(
   reference: EntityReference,
): Promise<RelationshipDefinition[]> {
   const { data } = await api.get<RelationshipDefinition[]>('/relationship-definitions', {
      params: reference,
   });
   return data;
}

export async function createRelationship(
   relationCode: string,
   source: EntityReference,
   target: EntityReference,
): Promise<ProductRelationship> {
   const { data } = await api.post<ProductRelationship>('/relationships', {
      relation_code: relationCode,
      source,
      target,
      metadata: {},
   });
   return data;
}

export async function deleteRelationship(id: string): Promise<void> {
   await api.delete('/relationships/' + id);
}

export async function setRelationshipPolicy(
   relationCode: string,
   isEnabled: boolean,
): Promise<RelationshipPolicy> {
   const { data } = await api.put<RelationshipPolicy>(
      '/relationship-policies/' + relationCode,
      { is_enabled: isEnabled },
   );
   return data;
}

export async function getRelationshipLifecycleHistory(
   reference: EntityReference,
): Promise<{ items: RelationshipLifecycleHistory[]; total: number }> {
   const { data } = await api.get('/relationship-lifecycle-history', {
      params: {
         ...reference,
         limit: 100,
         offset: 0,
      },
   });
   return data;
}

export async function restoreRelationship(id: string): Promise<ProductRelationship> {
   const { data } = await api.post<ProductRelationship>('/relationships/' + id + '/restore');
   return data;
}
