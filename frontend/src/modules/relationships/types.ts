export type RelationshipStorage = 'typed' | 'generic';
export type RelationshipDirection = 'outgoing' | 'incoming' | 'both';

export interface EntityReference {
   product_code: string;
   entity_type: string;
   entity_id: string;
}

export interface EntityPreview extends EntityReference {
   display_name: string;
   route_key: string;
   lifecycle_state: 'active' | 'archived' | 'deleted' | 'unavailable';
}

export interface ProductRelationship {
   id: string | null;
   relation_code: string;
   storage: RelationshipStorage;
   definition_version: number;
   source: EntityPreview;
   target: EntityPreview;
   metadata: Record<string, unknown>;
   created_at: string;
   created_by: string | null;
}

export interface RelationshipList {
   items: ProductRelationship[];
   total: number;
   limit: number;
   offset: number;
}

export interface RelationshipDefinition {
   relation_code: string;
   definition_version: number;
   source_product: string;
   source_type: string;
   target_product: string;
   target_type: string;
   source_label: string;
   target_label: string;
   storage: RelationshipStorage;
   source_max: number | null;
   target_max: number | null;
   enabled: boolean;
   can_manage: boolean;
   can_manage_policy: boolean;
}

export interface RelationshipPolicy {
   relation_code: string;
   is_enabled: boolean;
}

export interface RelationshipLifecycleHistory {
   id: string;
   operation_id: string;
   relationship_id: string | null;
   relation_code: string;
   definition_version: number;
   storage: RelationshipStorage | null;
   source: EntityPreview;
   target: EntityPreview;
   endpoint_side: 'source' | 'target';
   policy: 'restrict' | 'preserve_tombstone' | 'detach';
   reason: string;
   actor_id: string | null;
   occurred_at: string;
   can_restore: boolean;
}
