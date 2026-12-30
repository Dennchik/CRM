import { isStockUuid } from './stockPresentation.ts';
import type {
   StockDocument,
   StockDocumentKind,
   StockDocumentStatus,
   StockDraftKind,
} from './types';

export const DOCUMENT_KIND_LABELS: Record<StockDocumentKind, string> = {
   receipt: 'Приход',
   issue: 'Расход',
   transfer: 'Перемещение',
   adjustment: 'Инвентаризационная корректировка',
   reversal: 'Сторно',
};
export const DOCUMENT_STATUS_LABELS: Record<StockDocumentStatus, string> = {
   draft: 'Черновик',
   posted: 'Проведён',
   cancelled: 'Отменён',
   reversed: 'Сторнирован',
};
export const DRAFT_KIND_OPTIONS = Object.entries(DOCUMENT_KIND_LABELS)
   .filter(([value]) => value !== 'reversal')
   .map(([value, label]) => ({ value, label }));

export interface DraftLine {
   key: string;
   product_id: string;
   quantity: string;
   name: string;
   sku: string;
   unit: string;
}

export interface StockDraft {
   kind: StockDraftKind;
   warehouse_id: string;
   target_warehouse_id: string;
   document_at: string;
   comment: string;
   lines: DraftLine[];
}

export function newDraftLine(): DraftLine {
   return {
      key: crypto.randomUUID(),
      product_id: '',
      quantity: '',
      name: '',
      sku: '',
      unit: '',
   };
}

export function localDocumentDate(iso: string): string {
   const date = new Date(iso);
   if (Number.isNaN(date.valueOf())) return '';
   const pad = (value: number) => String(value).padStart(2, '0');
   return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function emptyStockDraft(): StockDraft {
   return {
      kind: 'receipt',
      warehouse_id: '',
      target_warehouse_id: '',
      document_at: localDocumentDate(new Date().toISOString()),
      comment: '',
      lines: [newDraftLine()],
   };
}

export function documentToDraft(document: StockDocument): StockDraft {
   return {
      kind: document.kind === 'reversal' ? 'receipt' : document.kind,
      warehouse_id: document.warehouse_id,
      target_warehouse_id: document.target_warehouse_id ?? '',
      document_at: localDocumentDate(document.document_at),
      comment: document.comment,
      lines: document.lines.map((line) => ({
         key: line.id,
         product_id: line.product_id,
         quantity: line.quantity,
         name: line.snapshot.name ?? line.product_id,
         sku: line.snapshot.sku ?? '',
         unit: line.snapshot.unit ?? '',
      })),
   };
}

export function normalizedDraftQuantity(
   input: string,
   allowZero: boolean
): string | null {
   const match = /^(\d+)(?:[.,](\d+))?$/.exec(input.trim());
   if (!match) return null;
   const integer = match[1]!.replace(/^0+(?=\d)/, '');
   const fraction = (match[2] ?? '').replace(/0+$/, '');
   if (integer.length > 18 || fraction.length > 6) return null;
   if (!allowZero && integer === '0' && !fraction) return null;
   return `${integer}${fraction ? `.${fraction}` : ''}`;
}

export function stockDraftCommand(
   draft: StockDraft,
   original: StockDocument | null = null
) {
   const errors: string[] = [];
   if (!isStockUuid(draft.warehouse_id)) errors.push('Выберите склад.');
   if (draft.kind === 'transfer') {
      if (!isStockUuid(draft.target_warehouse_id))
         errors.push('Выберите склад назначения.');
      else if (draft.warehouse_id === draft.target_warehouse_id)
         errors.push('Склады перемещения должны различаться.');
   }
   if (draft.kind === 'adjustment' && !draft.comment.trim())
      errors.push('Укажите причину инвентаризационной корректировки.');
   if (draft.comment.length > 4000)
      errors.push('Комментарий не должен превышать 4000 символов.');
   const date = new Date(draft.document_at);
   if (
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?$/.test(draft.document_at) ||
      Number.isNaN(date.valueOf()) ||
      localDocumentDate(date.toISOString()) !==
         (draft.document_at.length === 16
            ? `${draft.document_at}:00`
            : draft.document_at)
   ) {
      errors.push('Укажите корректные дату и время документа.');
   }
   if (!draft.lines.length || draft.lines.length > 200)
      errors.push('В документе должно быть от 1 до 200 строк.');
   const products = new Set<string>();
   const lines = draft.lines.map((line, index) => {
      if (!isStockUuid(line.product_id))
         errors.push(`Строка ${index + 1}: выберите товар.`);
      else if (products.has(line.product_id))
         errors.push(`Строка ${index + 1}: товар уже есть в документе.`);
      products.add(line.product_id);
      const quantity = normalizedDraftQuantity(
         line.quantity,
         draft.kind === 'adjustment'
      );
      if (quantity === null)
         errors.push(
            `Строка ${index + 1}: укажите ${draft.kind === 'adjustment' ? 'неотрицательное' : 'положительное'} количество, до 18 знаков целой части и до 6 после запятой.`
         );
      return { product_id: line.product_id, quantity: quantity ?? '' };
   });
   return {
      errors,
      payload: {
         kind: draft.kind,
         warehouse_id: draft.warehouse_id,
         target_warehouse_id:
            draft.kind === 'transfer' ? draft.target_warehouse_id : null,
         document_at:
            original &&
            localDocumentDate(original.document_at) === draft.document_at
               ? original.document_at
               : Number.isNaN(date.valueOf())
                 ? ''
                 : date.toISOString(),
         comment: draft.comment,
         lines,
         ...(original ? { expected_version: original.version } : {}),
      },
   };
}
