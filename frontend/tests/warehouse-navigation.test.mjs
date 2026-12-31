import assert from 'node:assert/strict';
import test from 'node:test';
import {
   documentSection,
   fittingNavigationCount,
   buildWarehouseNavigation,
} from '../src/modules/warehouse/warehouseNavigation.ts';

const labels = {
   'warehouse.receipt': 'Приход',
   'warehouse.issue': 'Расход',
   'warehouse.transfer': 'Перемещение',
   'warehouse.adjustment': 'Корректировка',
};
const warehouseNavigation = buildWarehouseNavigation(
   (key) => ({ label: labels[key] ?? key, to: key }),
   true
);

test('меню учитывает ширину «Ещё» и каждый промежуток, включая точную границу', () => {
   assert.equal(fittingNavigationCount([80, 120, 90], 302, 70, 4), 2);
   assert.equal(fittingNavigationCount([80, 120, 90], 277, 70, 4), 1);
   assert.equal(fittingNavigationCount([80, 120, 90], 278, 70, 4), 2);
   assert.equal(fittingNavigationCount([80, 120, 90], 372, 70, 4), 3);
});

test('при сужении пункты уходят в конец, при расширении восстанавливаются без потерь', () => {
   const widths = warehouseNavigation.map(() => 100);
   for (const available of [1000, 400, 60, 400, 1000]) {
      const count = fittingNavigationCount(widths, available, 60, 4);
      assert.deepEqual(
         [
            ...warehouseNavigation.slice(0, count),
            ...warehouseNavigation.slice(count),
         ],
         warehouseNavigation
      );
      assert.ok(count >= 0 && count <= widths.length);
   }
   assert.equal(fittingNavigationCount(widths, 60, 60, 4), 0);
   assert.equal(fittingNavigationCount(widths, 1000, 60, 4), widths.length);
});

test('разделы документов используют существующие виды операций и безопасно отклоняют неверный query', () => {
   const operations = warehouseNavigation.filter((item) => item.kind);
   assert.deepEqual(
      operations.map((item) => item.label),
      ['Приход', 'Расход', 'Перемещение', 'Корректировка']
   );
   for (const item of operations) {
      assert.equal(item.to, 'warehouse.' + item.kind);
      assert.equal(documentSection(item.kind), item.kind);
   }
   for (const invalid of [
      undefined,
      null,
      ['receipt'],
      'reversal',
      '__proto__',
      'toString',
      'unknown',
   ]) {
      assert.equal(documentSection(invalid), '');
   }
});

test('недоступные стороны и закрытые пункты отсутствуют в меню склада', () => {
   const items = buildWarehouseNavigation(
      (key) =>
         key === 'warehouse.stock'
            ? { label: 'Остатки с сервера', to: '/warehouse/stock' }
            : undefined,
      false
   );
   assert.deepEqual(items, [
      { label: 'Остатки с сервера', to: '/warehouse/stock' },
   ]);
   assert.deepEqual(
      buildWarehouseNavigation(() => undefined, false),
      []
   );
});
