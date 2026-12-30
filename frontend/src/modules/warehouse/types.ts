export interface WarehouseEntity {
   id: string;
   tenant_id: string;
   created_at: string;
   updated_at: string;
   archived_at: string | null;
   archived_by: string | null;
}

export interface Warehouse extends WarehouseEntity {
   code: string;
   name: string;
   address: string | null;
   description: string | null;
}

export interface WarehouseProduct extends WarehouseEntity {
   sku: string;
   name: string;
   unit: string;
   barcode: string | null;
   description: string | null;
}

export interface WarehouseList<T> {
   items: T[];
   total: number;
   limit: number;
   offset: number;
}

export interface StockBalance {
   warehouse_id: string;
   product_id: string;
   warehouse_name: string;
   product_name: string;
   product_sku: string;
   unit: string;
   on_hand: string;
   reserved: string;
   available: string;
   stock_version: number;
}

export interface StockMovement {
   id: string;
   document_line_id: string;
   warehouse_id: string;
   product_id: string;
   warehouse_name: string;
   product_name: string;
   product_sku: string;
   unit: string;
   quantity: string;
   created_at: string;
   reverses_movement_id: string | null;
}

export type StockDraftKind = 'receipt' | 'issue' | 'transfer' | 'adjustment';
export type StockDocumentKind = StockDraftKind | 'reversal';
export type StockDocumentStatus = 'draft' | 'posted' | 'cancelled' | 'reversed';

export interface StockDocument {
   created_at?: string | null;
   actor_id?: string | null;
   posted_at?: string | null;
   posted_by?: string | null;
   id: string;
   number: string;
   kind: StockDocumentKind;
   status: StockDocumentStatus;
   version: number;
   warehouse_id: string;
   warehouse_name: string | null;
   target_warehouse_id: string | null;
   target_warehouse_name: string | null;
   reversal_of_id: string | null;
   document_at: string;
   comment: string;
   lines: {
      id: string;
      product_id: string;
      quantity: string;
      snapshot: Record<string, string>;
      stock_version: number | null;
      counted_from: string | null;
   }[];
}

export interface StockHistoryEntry {
   action: string;
   actor_id: string;
   created_at: string;
   details: Record<string, unknown>;
}
