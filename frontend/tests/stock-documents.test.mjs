import assert from 'node:assert/strict';
import test from 'node:test';

import { documentToDraft, emptyStockDraft, normalizedDraftQuantity, stockDraftCommand } from '../src/modules/warehouse/stockDocuments.ts';

const warehouseId = '00112233-4455-6677-8899-aabbccddeeff';
const targetId = '10112233-4455-6677-8899-aabbccddeeff';
const productId = '20112233-4455-6677-8899-aabbccddeeff';

function validDraft(kind = 'receipt') {
   const draft = emptyStockDraft();
   draft.kind = kind;
   draft.warehouse_id = warehouseId;
   draft.target_warehouse_id = kind === 'transfer' ? targetId : '';
   draft.comment = kind === 'adjustment' ? 'Пересчёт' : '';
   draft.lines[0] = { ...draft.lines[0], product_id: productId, quantity: '1,250000', name: 'Кабель', sku: 'К-01', unit: 'м' };
   return draft;
}

test('количество нормализуется точно, без округления и экспоненты', () => {
   assert.equal(normalizedDraftQuantity(' 9007199254740993,123456 ', false), '9007199254740993.123456');
   assert.equal(normalizedDraftQuantity('00012.3400000', false), '12.34');
   assert.equal(normalizedDraftQuantity('999999999999999999.999999', false), '999999999999999999.999999');
   for (const value of ['1e3', '-1', 'NaN', 'Infinity', '1.0000001', '1000000000000000000', '', '.1']) {
      assert.equal(normalizedDraftQuantity(value, false), null, value);
   }
   assert.equal(normalizedDraftQuantity('0,000000', true), '0');
   assert.equal(normalizedDraftQuantity('0', false), null);
});

for (const kind of ['receipt', 'issue', 'transfer', 'adjustment']) {
   test(`команда черновика ${kind} соответствует внешнему контракту`, () => {
      const { payload, errors } = stockDraftCommand(validDraft(kind));
      assert.deepEqual(errors, []);
      assert.equal(payload.kind, kind);
      assert.equal(payload.target_warehouse_id, kind === 'transfer' ? targetId : null);
      assert.deepEqual(payload.lines, [{ product_id: productId, quantity: '1.25' }]);
      assert.equal('expected_version' in payload, false);
      assert.equal(new Date(payload.document_at).valueOf() > 0, true);
   });
}

test('перемещение требует другой склад; скрытый целевой склад не отправляется для прихода', () => {
   const draft = validDraft('transfer');
   draft.target_warehouse_id = warehouseId;
   assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('различаться')));
   draft.target_warehouse_id = '';
   assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('назначения')));
   draft.kind = 'receipt';
   draft.target_warehouse_id = targetId;
   assert.equal(stockDraftCommand(draft).payload.target_warehouse_id, null);
});

test('ноль допустим только при пересчёте с указанной причиной', () => {
   const draft = validDraft('adjustment');
   draft.lines[0].quantity = '0';
   assert.deepEqual(stockDraftCommand(draft).errors, []);
   draft.comment = '   ';
   assert.ok(stockDraftCommand(draft).errors.length);
   draft.kind = 'issue';
   assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('положительное')));
});

test('товар не повторяется, пустые ссылки и лишние строки не отправляются как корректная команда', () => {
   const draft = validDraft();
   draft.lines.push({ ...draft.lines[0], key: 'other' });
   assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('уже есть')));
   draft.lines = [];
   assert.ok(stockDraftCommand(draft).errors.length);
   draft.lines = Array.from({ length: 201 }, (_, index) => ({ key: String(index), product_id: '', quantity: '1', name: '', sku: '', unit: '' }));
   assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('200')));
   draft.warehouse_id = '../foreign';
   assert.ok(stockDraftCommand(draft).errors.includes('Выберите склад.'));
});

test('редактирование сохраняет версию и точный исходный момент времени', () => {
   const document = {
      id: targetId, kind: 'receipt', version: 7, warehouse_id: warehouseId,
      target_warehouse_id: null, document_at: '2026-12-29T14:15:16.123456+03:00', comment: 'Исходный',
      lines: [{ id: 'line', product_id: productId, quantity: '12.000000', snapshot: { name: 'Кабель', sku: 'К-01', unit: 'м' } }],
   };
   const draft = documentToDraft(document);
   draft.comment = 'Изменённый';
   const { payload, errors } = stockDraftCommand(draft, document);
   assert.deepEqual(errors, []);
   assert.equal(payload.expected_version, 7);
   assert.equal(payload.document_at, document.document_at);
   assert.equal(document.comment, 'Исходный');
   assert.deepEqual(Object.keys(payload.lines[0]).sort(), ['product_id', 'quantity']);
});

test('некорректная дата не превращается в другой календарный день', () => {
   const draft = validDraft();
   for (const date of ['', 'invalid', '2026-02-30T10:00:00']) {
      draft.document_at = date;
      assert.ok(stockDraftCommand(draft).errors.some(message => message.includes('дату')));
   }
});
