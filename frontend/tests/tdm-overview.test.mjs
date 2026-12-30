import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createRenderer } from 'vue';
import { maintenanceAllowed, operationExplanation, placementLabel, TDM_OPERATION_LABELS } from '../src/modules/platform/types/tdmOverview.ts';

registerHooks({
   resolve(specifier, context, nextResolve) {
      return nextResolve(specifier.startsWith('@/') ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href : specifier, context);
   },
});
const { api } = await import('../src/core/api.ts');
const { useTdmOrganizations } = await import('../src/modules/platform/composables/useTdmOrganizations.ts');
const organization = (id, status = 'ready') => ({
   tenant_id: id, organization_name: `Организация ${id}`, organization_slug: id,
   organization_active: true, placement_id: `placement-${id}`, placement_status: status,
   cluster_active: true,
});
const renderer = createRenderer({
   patchProp() {}, insert() {}, remove() {}, setElementText() {}, setText() {},
   createElement: () => ({}), createText: () => ({}), createComment: () => ({}),
   parentNode: () => null, nextSibling: () => null,
});
function mount(t) {
   let state;
   const app = renderer.createApp({ setup() { state = useTdmOrganizations(); return () => null; } });
   app.mount({});
   t.after(() => app.unmount());
   return { state, app };
}
function deferred() {
   let resolve;
   const promise = new Promise(done => { resolve = done; });
   return { promise, resolve };
}

test('состояние реестра не подменяется обещанием доступного подключения', () => {
   assert.equal(placementLabel('ready'), 'База подготовлена');
   assert.equal(placementLabel(null), 'База ещё не назначена');
   assert.equal(maintenanceAllowed(null), false);
   assert.equal(maintenanceAllowed(organization('a', 'moving')), false);
   assert.equal(maintenanceAllowed({ ...organization('a'), cluster_active: false }), false);
   assert.equal(maintenanceAllowed(organization('a')), true);
   assert.equal(maintenanceAllowed({ ...organization('a'), organization_active: false }), true);
});

test('история объясняет ожидание, автоматический повтор и ненастроенное хранение', () => {
   assert.match(operationExplanation({ status: 'queued' }), /начнётся/);
   assert.match(operationExplanation({ status: 'retry' }), /автоматический повтор/);
   assert.match(operationExplanation({ status: 'failed', error_code: 'backup_storage_not_configured' }), /хранилище/);
   assert.equal(TDM_OPERATION_LABELS.backup, 'Создание резервной копии');
   assert.equal(TDM_OPERATION_LABELS.decommission, 'Удаление базы');
});

test('поздний поиск не возвращает прежние организации в список', async t => {
   const first = deferred();
   let count = 0;
   const get = t.mock.method(api, 'get', () => ++count === 1 ? first.promise : Promise.resolve({ data: { items: [organization('b')], total: 1 } }));
   const { state } = mount(t);
   const pending = state.load();
   state.filter({ value: 'Новый поиск' });
   await state.load();
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   first.resolve({ data: { items: [organization('a')], total: 1 } });
   await pending;
   assert.equal(state.options.value[0].value, 'b');
   assert.equal(state.selected.value, null);
});

test('обновление выбранной организации проверяет её даже вне страницы поиска', async t => {
   let count = 0;
   const get = t.mock.method(api, 'get', async () => ({ data: {
      items: ++count === 1 ? [organization('a')] : count === 2 ? [organization('b')] : [organization('a', 'failed')], total: 1,
   } }));
   const { state } = mount(t);
   await state.load(); state.choose('a');
   state.filter({ value: 'Другая организация' });
   await state.load();
   assert.equal(get.mock.calls[2].arguments[1].params.tenant_id, 'a');
   assert.equal(state.selected.value.placement_status, 'failed');
   assert.equal(maintenanceAllowed(state.selected.value), false);
   assert.equal(state.options.value[0].value, 'a');
});

test('исчезнувшая организация снимается с выбора, запросы при уходе отменяются', async t => {
   let count = 0;
   t.mock.method(api, 'get', async () => ({ data: { items: ++count === 1 ? [organization('a')] : [], total: count === 1 ? 1 : 0 } }));
   const { state, app } = mount(t);
   await state.load(); state.choose('a'); await state.load();
   assert.equal(state.selected.value, null);
   const response = deferred();
   const late = t.mock.method(api, 'get', () => response.promise);
   const pending = state.load(); app.unmount();
   assert.equal(late.mock.calls[0].arguments[1].signal.aborted, true);
   response.resolve({ data: { items: [organization('c')], total: 1 } });
   await pending;
   assert.deepEqual(state.options.value, []);
});
