import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, shallowRef } from 'vue';
registerHooks({
   resolve(specifier, context, next) {
      return next(
         specifier.startsWith('@/')
            ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href
            : specifier,
         context
      );
   },
});
globalThis.localStorage = {
   getItem: () => null,
   setItem() {},
   removeItem() {},
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useStockQuery } =
   await import('../src/modules/warehouse/composables/useStockQuery.ts');
const { viewQuery } = await import('../src/components/list-views.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
function setup(t, resource = 'documents', initial = {}) {
   const pinia = createPinia();
   setActivePinia(pinia);
   const auth = useAuthStore();
   auth.$patch({ tenantId: 'a' });
   const filters = shallowRef(initial),
      requests = [];
   const original = api.get;
   api.get = async (path, config) => {
      requests.push({ path, config });
      return { data: { items: [], total: 0 } };
   };
   const scope = effectScope();
   const controller = scope.run(() =>
      useStockQuery(() => ({ resource, params: filters.value }))
   );
   t.after(() => {
      scope.stop();
      api.get = original;
      disposePinia(pinia);
   });
   return { auth, filters, requests, controller };
}
test('Применение фильтров и сортировки выполняет ровно один запрос с первой страницы', async (t) => {
   const { controller, requests, filters } = setup(t);
   await tick();
   requests.length = 0;
   await controller.applyView({ sort: 'date', dir: 'desc', size: '20' }, () => {
      filters.value = { status: 'posted', search: 'Номер' };
   });
   assert.equal(requests.length, 1);
   assert.deepEqual(requests[0].config.params, {
      status: 'posted',
      search: 'Номер',
      sort_by: 'date',
      order: 'desc',
      limit: 20,
      offset: 0,
   });
   assert.equal(controller.page.value, 1);
});
test('Движения сохраняют текущий товар и склад при применении вида', async (t) => {
   const { controller, requests } = setup(t, 'movements', {
      warehouse_id: 'warehouse-a',
      product_id: 'product-a',
   });
   await tick();
   await controller.applyView({ sort: 'quantity', dir: 'desc', size: '5' });
   assert.equal(requests.at(-1).config.params.warehouse_id, 'warehouse-a');
   assert.equal(requests.at(-1).config.params.product_id, 'product-a');
   assert.equal(requests.at(-1).config.params.limit, 6);
   assert.deepEqual(
      viewQuery('warehouse-movements', controller.captureView()),
      { sort: 'quantity', dir: 'desc', size: '5' }
   );
});
test('Вид документа и контекст организации не записываются в снимок другого раздела', () => {
   assert.deepEqual(
      viewQuery('warehouse-documents-receipt', {
         kind: 'issue',
         status: 'draft',
         tenant_id: 'b',
         search: 'Номер',
      }),
      { status: 'draft', search: 'Номер' }
   );
   assert.deepEqual(
      viewQuery('activities', {
         kind: 'call',
         deal: 'deal',
         sort: 'title',
         size: '100',
      }),
      { kind: 'call', deal: 'deal' }
   );
});
test('Смена организации отменяет прежний ответ при применении складского вида', async (t) => {
   const { auth, controller } = setup(t);
   await tick();
   let resolve;
   api.get = () => new Promise((r) => (resolve = r));
   const applying = controller.applyView({ sort: 'date' });
   const previous = resolve;
   auth.tenantId = 'b';
   previous({ data: { items: [{ id: 'foreign' }], total: 1 } });
   await applying;
   assert.deepEqual(controller.items.value, []);
   resolve({ data: { items: [], total: 0 } });
   await tick();
});
