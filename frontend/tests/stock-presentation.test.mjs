import assert from 'node:assert/strict';
import test from 'node:test';

import { formatStockQuantity, isStockUuid, movementLabel } from '../src/modules/warehouse/stockPresentation.ts';

test('большие и дробные количества отображаются без потери точности', () => {
   assert.equal(formatStockQuantity('9007199254740993.123456'), '9\u00a0007\u00a0199\u00a0254\u00a0740\u00a0993,123456');
   assert.equal(formatStockQuantity('-0.000001'), '-0,000001');
   assert.equal(formatStockQuantity('12.340000'), '12,34');
   assert.equal(formatStockQuantity('0.000000'), '0');
});

test('некорректное количество не превращается в выдуманный остаток', () => {
   assert.equal(formatStockQuantity('unknown'), 'unknown');
});

test('карточка движений принимает только полный идентификатор', () => {
   assert.equal(isStockUuid('00112233-4455-6677-8899-aabbccddeeff'), true);
   assert.equal(isStockUuid(''), false);
   assert.equal(isStockUuid('../another-tenant'), false);
});

test('сторно определяется по ссылке на движение, а не только по знаку', () => {
   assert.equal(movementLabel('-1.00', null), 'Списание');
   assert.equal(movementLabel('1.00', null), 'Поступление');
   assert.equal(movementLabel('1.00', 'movement'), 'Сторно');
   assert.equal(movementLabel('-1.00', 'movement'), 'Сторно');
});
