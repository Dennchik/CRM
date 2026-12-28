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
