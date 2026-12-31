import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';

registerHooks({
   resolve(specifier, context, nextResolve) {
      if (specifier.startsWith('@/'))
         return nextResolve(
            new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href,
            context
         );
      return nextResolve(specifier, context);
   },
});
globalThis.localStorage = {
   getItem: () => null,
   setItem() {},
   removeItem() {},
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useProductAccessStore, productRouteAccess } =
   await import('../src/modules/platform/productAccess.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
function deferred() {
   let resolve;
   const promise = new Promise((done) => {
      resolve = done;
   });
   return { promise, resolve };
}
function setup(t) {
   const pinia = createPinia();
   setActivePinia(pinia);
   t.after(() => disposePinia(pinia));
   const auth = useAuthStore();
   auth.$patch({
      token: 'test-token',
      tenantId: 'a',
      user: {
         memberships: [
            { tenant_id: 'a', role_code: 'member', is_active: true },
            { tenant_id: 'b', role_code: 'owner', is_active: true },
         ],
      },
   });
   return { auth, access: useProductAccessStore() };
}

const participant = (product, permission, route, key, available = true) => ({
   product_code: product,
   name: product,
   available,
   permissions: [permission],
   navigation: [
      { item_code: key, label: 'Название с сервера', route, permission },
   ],
});

test('общий запрос формирует меню трёх продуктов с подписями сервера', async (t) => {
   const rows = [
      participant('crm', 'company.view', '/companies', 'crm.companies'),
      participant('tasks', 'task.view', '/tasks', 'tasks.tasks'),
      participant(
         'warehouse',
         'warehouse.view',
         '/warehouse/stock',
         'warehouse.stock'
      ),
   ];
   const get = t.mock.method(api, 'get', async () => ({ data: rows }));
   const { access } = setup(t);
   await access.load();
   assert.equal(
      get.mock.calls[0].arguments[0],
      '/organizations/current/product-access'
   );
   assert.equal(get.mock.callCount(), 1);
   assert.equal(access.navigation.length, 3);
   assert.equal(access.menuItem('crm.companies').label, 'Название с сервера');
});

for (const [product, permission, path, key] of [
   ['crm', 'company.view', '/companies', 'crm.companies'],
   ['tasks', 'task.view', '/tasks', 'tasks.tasks'],
   ['warehouse', 'warehouse.view', '/warehouse/stock', 'warehouse.stock'],
])
   test('единый запрет и повторная проверка: ' + product, async (t) => {
      const get = t.mock.method(api, 'get', async () => ({
         data: [participant(product, permission, path, key)],
      }));
      const { access } = setup(t);
      assert.equal(await productRouteAccess(product, permission), true);
      get.mock.mockImplementation(async () => ({
         data: [participant(product, permission, path, key, false)],
      }));
      assert.notEqual(await productRouteAccess(product, permission), true);
      assert.equal(access.navigation.length, 0);
   });

test('неизвестный ключ, чужой адрес и пункт без полномочия не попадают в меню', async (t) => {
   const row = participant(
      'crm',
      'company.view',
      '/companies',
      'crm.companies'
   );
   row.navigation.push(
      { ...row.navigation[0], item_code: 'unknown.key' },
      { ...row.navigation[0], route: '//example.com' },
      { ...row.navigation[0], permission: 'company.delete' }
   );
   t.mock.method(api, 'get', async () => ({ data: [row] }));
   const { access } = setup(t);
   await access.load();
   assert.equal(access.navigation.length, 1);
});

test('смена организации очищает все продукты и игнорирует запоздалый ответ', async (t) => {
   const old = deferred();
   const current = deferred();
   let calls = 0;
   t.mock.method(api, 'get', () =>
      ++calls === 1 ? old.promise : current.promise
   );
   const { auth, access } = setup(t);
   auth.setTenant('b');
   assert.deepEqual(access.navigation, []);
   current.resolve({
      data: [participant('tasks', 'task.view', '/tasks', 'tasks.tasks')],
   });
   await tick();
   old.resolve({
      data: [participant('crm', 'company.view', '/companies', 'crm.companies')],
   });
   await tick();
   assert.deepEqual(
      access.navigation.map((item) => item.product),
      ['tasks']
   );
});

test('смена роли во время проверки отменяет прямой переход', async (t) => {
   const old = deferred();
   let calls = 0;
   t.mock.method(api, 'get', () =>
      ++calls === 1 ? old.promise : Promise.resolve({ data: [] })
   );
   const { auth } = setup(t);
   const pending = productRouteAccess('crm', 'company.view');
   auth.user.memberships[0].role_code = 'admin';
   old.resolve({
      data: [participant('crm', 'company.view', '/companies', 'crm.companies')],
   });
   assert.equal(await pending, false);
});

test('сбой общего запроса закрывает все разделы, повтор возвращает доступ', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({
      data: [participant('tasks', 'task.view', '/tasks', 'tasks.tasks')],
   }));
   const { access } = setup(t);
   await access.load();
   get.mock.mockImplementation(async () => {
      throw new Error('недоступно');
   });
   await access.load(true);
   assert.deepEqual(access.navigation, []);
   get.mock.mockImplementation(async () => ({
      data: [participant('tasks', 'task.view', '/tasks', 'tasks.tasks')],
   }));
   await access.load(true);
   assert.equal(access.hasPermission('tasks', 'task.view'), true);
});
