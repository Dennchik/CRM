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
            : ['./workspace', './list-views'].includes(specifier)
              ? `${specifier}.ts`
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
const { defaultWorkspace, cloneWorkspace } =
   await import('../src/modules/dashboard/workspace.ts');
const { useDefaultListView } =
   await import('../src/components/useDefaultListView.ts');
const { hasExplicitViewQuery } =
   await import('../src/components/list-views.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const preference = (version = 3, id = 'view') => ({
   data: {
      version,
      layout: { ...defaultWorkspace(), list_defaults: { tasks: id } },
   },
});
function setup(t, route = {}, get) {
   const pinia = createPinia();
   setActivePinia(pinia);
   const auth = useAuthStore();
   auth.$patch({
      token: 'test',
      tenantId: 'a',
      user: {
         id: 'user',
         memberships: ['a', 'b'].map((tenant_id) => ({
            tenant_id,
            role_code: 'member',
            is_active: true,
         })),
      },
   });
   const original = { get: api.get, put: api.put };
   api.get = get ?? (async () => preference());
   const calls = [],
      query = shallowRef({}),
      items = shallowRef([{ id: 'view' }]);
   const scope = effectScope();
   const state = scope.run(() =>
      useDefaultListView({
         resource: () => 'tasks',
         identity: () => `${auth.user?.id}:${auth.tenantId}`,
         ready: () => true,
         items: () => items.value,
         query: () => query.value,
         routeQuery: () => route,
         apply: async (id) => {
            calls.push(id);
         },
      })
   );
   t.after(() => {
      scope.stop();
      Object.assign(api, original);
      disposePinia(pinia);
   });
   return { auth, state, calls, query, items };
}
test('Начальное открытие применяет личный вариант ровно один раз', async (t) => {
   const { state, calls } = setup(t);
   await tick();
   assert.deepEqual(calls, ['view']);
   await state.reloadDefaults();
   await tick();
   assert.deepEqual(calls, ['view']);
});
test('Условия из ссылки имеют приоритет', async (t) => {
   const { calls } = setup(t, { status: 'done' });
   await tick();
   assert.deepEqual(calls, []);
   assert.equal(hasExplicitViewQuery('tasks', { page: '2' }), true);
   assert.equal(
      hasExplicitViewQuery('warehouse-documents-receipt', { kind: 'receipt' }),
      false
   );
});
test('Действие пользователя до чтения настроек отменяет автоматическое применение', async (t) => {
   let resolve;
   const { calls, state } = setup(
      t,
      {},
      () => new Promise((r) => (resolve = r))
   );
   state.markInteracted();
   resolve(preference());
   await tick();
   assert.deepEqual(calls, []);
});
test('Изменённые условия не заменяются поздним вариантом по умолчанию', async (t) => {
   let resolve;
   const { calls, query } = setup(
      t,
      {},
      () => new Promise((r) => (resolve = r))
   );
   query.value = { status: 'open' };
   resolve(preference());
   await tick();
   assert.deepEqual(calls, []);
});
test('Удалённое или недоступное представление не применяется', async (t) => {
   const { calls, state } = setup(t, {}, async () => preference(3, 'missing'));
   await tick();
   assert.deepEqual(calls, []);
   assert.equal(state.defaultId.value, 'missing');
});
test('Выбор по умолчанию отправляет текущую версию и обновляет общие личные настройки', async (t) => {
   const { state } = setup(t);
   await tick();
   let sent;
   api.put = async (...args) => {
      sent = args;
      return preference(4, 'new');
   };
   assert.equal(await state.setDefault('new'), true);
   assert.equal(sent[0], '/platform/list-views/tasks/default');
   assert.deepEqual(sent[1], { expected_version: 3, view_id: 'new' });
   assert.equal(state.defaultId.value, 'new');
});
test('Копирование рабочего стола не изменяет словарь исходных вариантов', () => {
   const original = { ...defaultWorkspace(), list_defaults: { tasks: 'a' } };
   const copy = cloneWorkspace(original);
   copy.list_defaults.tasks = 'b';
   assert.equal(original.list_defaults.tasks, 'a');
});
