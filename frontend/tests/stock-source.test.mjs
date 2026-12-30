import assert from 'node:assert/strict';
import test from 'node:test';
import { stockDocumentSource } from '../src/modules/warehouse/stockDocumentSource.ts';
const id = '30112233-4455-6677-8899-aabbccddeeff';
test('обычный документ создаётся без источника', () => {
   assert.deepEqual(stockDocumentSource({}, 'a'), { source: null, error: '' });
});
for (const entity_type of ['company', 'deal']) test(`разрешён источник ${entity_type} текущей организации`, () => {
   assert.deepEqual(stockDocumentSource({ source_type: entity_type, source_id: id, source_tenant: 'a' }, 'a'), {
      source: { entity_type, entity_id: id }, error: '',
   });
});
for (const query of [
   { source_type: 'company', source_id: id, source_tenant: 'other' },
   { source_type: 'company', source_id: 'bad', source_tenant: 'a' },
   { source_type: 'task', source_id: id, source_tenant: 'a' },
   { source_type: ['deal', 'company'], source_id: id, source_tenant: 'a' },
   { source_id: id },
]) test(`небезопасный или неполный контекст отклоняется: ${JSON.stringify(query)}`, () => {
   const result = stockDocumentSource(query, 'a');
   assert.equal(result.source, null);
   assert.ok(result.error);
});
