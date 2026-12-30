import assert from 'node:assert/strict';
import test from 'node:test';
import {
   documentColumns,
   catalogColumns,
} from '../src/modules/warehouse/warehouseColumns.ts';

test('перемещение предоставляет отдельные реальные поля складов, приход — поставщика с указанием недоступности', () => {
   const transfer = documentColumns('transfer');
   assert.equal(
      transfer.find((column) => column.key === 'warehouse').label,
      'Склад-отправитель'
   );
   assert.equal(
      transfer.find((column) => column.key === 'target_warehouse')
         .defaultVisible,
      true
   );
   const receipt = documentColumns('receipt');
   assert.ok(
      receipt.find((column) => column.key === 'supplier').unavailableReason
   );
   assert.equal(
      receipt.find((column) => column.key === 'target_warehouse')
         .defaultVisible,
      false
   );
   assert.equal(
      receipt.find((column) => column.key === 'created_at').unavailableReason,
      undefined
   );
});

test('наборы полей не содержат повторов и не включают отсутствующие данные по умолчанию', () => {
   for (const columns of [
      documentColumns('receipt'),
      documentColumns('issue'),
      documentColumns('transfer'),
      documentColumns('adjustment'),
      catalogColumns('warehouse'),
      catalogColumns('product'),
   ]) {
      assert.equal(
         new Set(columns.map((column) => column.key)).size,
         columns.length
      );
      for (const column of columns.filter((column) => column.unavailableReason))
         assert.equal(column.defaultVisible, false);
   }
});

test('каталог включает штрихкод и даты, но не выдаёт ещё не реализованные цены за рабочие поля', () => {
   const columns = catalogColumns('product');
   for (const key of [
      'barcode',
      'description',
      'created_at',
      'updated_at',
      'id',
   ])
      assert.equal(
         columns.find((column) => column.key === key).unavailableReason,
         undefined
      );
   for (const key of [
      'image',
      'available',
      'retail_price',
      'purchase_price',
      'vat_rate',
      'weight',
      'tags',
   ])
      assert.ok(columns.find((column) => column.key === key).unavailableReason);
});
