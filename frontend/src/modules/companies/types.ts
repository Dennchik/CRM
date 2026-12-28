export interface Company {
   id: string;
   tenant_id: string;
   name: string;
   website: string | null;
   phone: string | null;
   email: string | null;
   comment: string | null;
   created_at: string;
   updated_at: string;
   archived_at: string | null;
   archived_by: string | null;
}

export interface CompanyList {
   items: Company[];
   total: number;
   limit: number;
   offset: number;
}

export interface CompanyPayload {
   name: string;
   website: string | null;
   phone: string | null;
   email: string | null;
   comment: string | null;
}
