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
const { useWarehouseAccessStore, warehouseRouteAccess } =
   await import('../src/modules/warehouse/access.ts');
const data = (available = true, permissions = ['warehouse.view']) => ({
   data: [
      {
         product_code: 'warehouse',
         name: 'Складской учёт',
         available,
         permissions,
         navigation: [],
      },
   ],
});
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
   return { auth, access: useWarehouseAccessStore() };
}

test('загрузка объединяется, разрешения берутся с сервера, повторное открытие проверяет их снова', async (t) => {
   const first = deferred();
   const get = t.mock.method(api, 'get', () => first.promise);
   const { access } = setup(t);
   const waiting = access.load(true);
   assert.equal(get.mock.callCount(), 1);
   assert.equal(access.canView, false);
   first.resolve(data());
   await waiting;
   assert.equal(access.canView, true);
   assert.equal(access.hasPermission('warehouse.document.post'), false);
   get.mock.mockImplementation(async () => data(false));
   await access.load(true);
   assert.equal(access.canView, false);
});

test('смена организации сразу убирает доступ и игнорирует запоздалый ответ', async (t) => {
   const old = deferred();
   const current = deferred();
   let calls = 0;
   const get = t.mock.method(api, 'get', () =>
      ++calls === 1 ? old.promise : current.promise
   );
   const { auth, access } = setup(t);
   auth.setTenant('b');
   assert.equal(access.canView, false);
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   assert.equal(get.mock.calls[1].arguments[1].headers['X-Tenant-ID'], 'b');
   old.resolve(data());
   await tick();
   assert.equal(access.canView, false);
   assert.equal(access.loading, true);
   current.resolve(data(false));
   await access.load();
   assert.equal(access.canView, false);
});

test('ошибка обновления закрывает прежний доступ, повторная попытка восстанавливает его', async (t) => {
   const get = t.mock.method(api, 'get', async () => data());
   const { access } = setup(t);
   await access.load();
   assert.equal(access.canView, true);
   get.mock.mockImplementation(async () => {
      throw new Error('offline');
   });
   await access.load(true);
   assert.equal(access.canView, false);
   assert.ok(access.error);
   get.mock.mockImplementation(async () => data());
   await access.load();
   assert.equal(access.canView, true);
   assert.equal(access.error, '');
});

test('выход, неактивное членство и смена роли сбрасывают доступ', async (t) => {
   const get = t.mock.method(api, 'get', async () => data());
   const { auth, access } = setup(t);
   await access.load();
   auth.user.memberships[0].role_code = 'unknown';
   assert.equal(access.canView, false);
   await access.load();
   assert.equal(get.mock.callCount(), 2);
   auth.user.memberships[0].is_active = false;
   assert.equal(access.canView, false);
   await access.load(true);
   assert.equal(get.mock.callCount(), 2);
   auth.token = null;
   assert.equal(access.canView, false);
});

test('активации продукта недостаточно без права просмотра', async (t) => {
   t.mock.method(api, 'get', async () => data(true, []));
   const { access } = setup(t);
   await access.load();
   assert.equal(access.canView, false);
});

test('прямая ссылка проверяет право действия и повторно проверяет отключённый продукт', async (t) => {
   const get = t.mock.method(api, 'get', async () => data());
   setup(t);
   assert.equal(await warehouseRouteAccess('warehouse.view'), true);
   assert.deepEqual(await warehouseRouteAccess('warehouse.document.manage'), {
      name: 'warehouse-unavailable',
      replace: true,
   });
   get.mock.mockImplementation(async () => data(false));
   assert.deepEqual(await warehouseRouteAccess('warehouse.view'), {
      name: 'warehouse-unavailable',
      replace: true,
   });
});

test('переход отменяется, если во время проверки сменилась организация', async (t) => {
   const old = deferred();
   let calls = 0;
   t.mock.method(api, 'get', () =>
      ++calls === 1 ? old.promise : Promise.resolve(data())
   );
   const { auth } = setup(t);
   const transition = warehouseRouteAccess('warehouse.view');
   auth.setTenant('b');
   old.resolve(data());
   assert.equal(await transition, false);
});

test('право действия без права просмотра не открывает складскую страницу', async (t) => {
   t.mock.method(api, 'get', async () =>
      data(true, ['warehouse.document.manage'])
   );
   setup(t);
   assert.deepEqual(await warehouseRouteAccess('warehouse.document.manage'), {
      name: 'warehouse-unavailable',
      replace: true,
   });
});
