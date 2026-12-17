export interface ContactCompanyLink {
   id: string;
   company_id: string;
   company_name: string;
   role: string | null;
}

export interface CompanyContactLink {
   id: string;
   contact_id: string;
   contact_name: string;
   role: string | null;
}

export interface Contact {
   id: string;
   tenant_id: string;
   full_name: string;
   position: string | null;
   phone: string | null;
   email: string | null;
   comment: string | null;
   created_at: string;
   updated_at: string;
   companies: ContactCompanyLink[];
}

export interface ContactList {
   items: Contact[];
   total: number;
   limit: number;
   offset: number;
}

export interface ContactPayload {
   full_name: string;
   position: string | null;
   phone: string | null;
   email: string | null;
   comment: string | null;
}
