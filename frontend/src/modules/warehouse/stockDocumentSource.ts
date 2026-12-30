import { isStockUuid } from './stockPresentation.ts';

export interface StockDocumentSource {
   entity_type: 'company' | 'deal';
   entity_id: string;
}
export function stockDocumentSource(
   query: Record<string, unknown>,
   tenantId: string | null
) {
   const type = query.source_type,
      id = query.source_id,
      tenant = query.source_tenant;
   if (type === undefined && id === undefined && tenant === undefined)
      return { source: null, error: '' };
   if (
      (type !== 'company' && type !== 'deal') ||
      typeof id !== 'string' ||
      !isStockUuid(id) ||
      typeof tenant !== 'string' ||
      !tenantId ||
      tenant !== tenantId
   ) {
      return {
         source: null,
         error: 'Ссылка на источник некорректна или относится к другой организации. Откройте создание из нужной карточки заново.',
      };
   }
   return {
      source: { entity_type: type, entity_id: id } as StockDocumentSource,
      error: '',
   };
}
