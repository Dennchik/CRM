import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, reactive } from 'vue';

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
const { useTaskActivityAutomation } =
   await import('../src/modules/platform/composables/useTaskActivityAutomation.ts');
const { useEntityActivities } =
   await import('../src/modules/activities/useEntityActivities.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const configuration = { enabled: false, version: null, available: true };
function setup(t, role = 'owner') {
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
            role_code: role,
            is_active: true,
         })),
      },
   });
   const scope = effectScope();
   t.after(() => {
      scope.stop();
      disposePinia(pinia);
   });
   return { auth, run: (fn) => scope.run(fn) };
}
const response = (path) => ({
   data: path.endsWith('/deliveries')
      ? { items: [{ id: 'one' }], total: 25 }
      : path.endsWith('/status')
        ? { pending: 1 }
        : configuration,
});

test('участник без административной роли не загружает журнал', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => response(path));
   const { run } = setup(t, 'member');
   const state = run(useTaskActivityAutomation);
   await tick();
   assert.equal(get.mock.callCount(), 0);
   assert.equal(state.setting.value, null);
});

test('обновление сохраняет строки, смена организации очищает и отвергает поздний ответ', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => response(path));
   const { auth, run } = setup(t);
   const state = run(useTaskActivityAutomation);
   await tick();
   const pending = [];
   get.mock.mockImplementation(
      () => new Promise((resolve) => pending.push(resolve))
   );
   const refresh = state.load();
   assert.equal(state.rows.value[0].id, 'one');
   auth.setTenant('b');
   assert.deepEqual(state.rows.value, []);
   pending.slice(0, 3).forEach((resolve) => resolve(response('/deliveries')));
   await refresh;
   assert.deepEqual(state.rows.value, []);
   assert.equal(get.mock.calls.at(-1).arguments[1].headers['X-Tenant-ID'], 'b');
});

test('ротация токена текущего пользователя не сбрасывает таблицу', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => response(path));
   const { auth, run } = setup(t);
   const state = run(useTaskActivityAutomation);
   await tick();
   auth.token = 'rotated';
   assert.equal(get.mock.callCount(), 3);
   assert.equal(state.rows.value.length, 1);
});

test('успешная настройка сохраняется, даже если последующий журнал недоступен', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => response(path));
   const { run } = setup(t);
   const state = run(useTaskActivityAutomation);
   await tick();
   const put = t.mock.method(api, 'put', async () => ({
      data: { ...configuration, enabled: true, version: 'v2' },
   }));
   get.mock.mockImplementation(async () => {
      throw new Error('offline');
   });
   await state.configure(true);
   assert.equal(state.setting.value.enabled, true);
   assert.deepEqual(put.mock.calls[0].arguments[1], {
      enabled: true,
      expected_version: null,
   });
   assert.equal(state.busy.value, false);
});

for (const type of ['company', 'contact', 'deal', 'lead']) {
   test(`история ${type}: проверенный фильтр, 10 строк и очистка при смене карточки`, async (t) => {
      const get = t.mock.method(api, 'get', async () => ({
         data: { items: [{ id: 'activity' }], total: 12 },
      }));
      const { run } = setup(t, 'member');
      const target = reactive({ type, id: 'entity', enabled: true });
      const state = run(() => useEntityActivities(() => target));
      await tick();
      assert.equal(
         get.mock.calls[0].arguments[1].params[`${type}_id`],
         'entity'
      );
      assert.equal(get.mock.calls[0].arguments[1].params.limit, 10);
      get.mock.mockImplementation(() => new Promise(() => {}));
      target.id = 'other';
      assert.deepEqual(state.rows.value, []);
      assert.equal(state.page.value, 1);
   });
}

test('запрет чтения удаляет историю, обычная ошибка сохраняет строки', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({
      data: { items: [{ id: 'activity' }], total: 1 },
   }));
   const { run } = setup(t);
   const state = run(() =>
      useEntityActivities(() => ({
         type: 'company',
         id: 'entity',
         enabled: true,
      }))
   );
   await tick();
   get.mock.mockImplementation(async () => {
      throw new Error('offline');
   });
   await state.load();
   assert.equal(state.rows.value.length, 1);
   get.mock.mockImplementation(async () => {
      throw { isAxiosError: true, response: { status: 403 } };
   });
   await state.load();
   assert.deepEqual(state.rows.value, []);
   assert.equal(state.forbidden.value, true);
});

const { WAREHOUSE_AUTOMATION } =
   await import('../src/modules/platform/automationDesigner.ts');
test('складской журнал и переключение не обращаются к правилу задач', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => response(path));
   const put = t.mock.method(api, 'put', async () => ({ data: configuration }));
   const { run } = setup(t);
   const state = run(() => useTaskActivityAutomation(WAREHOUSE_AUTOMATION));
   await tick();
   await state.configure(true);
   assert.ok(
      get.mock.calls.every((call) =>
         call.arguments[0].startsWith(WAREHOUSE_AUTOMATION.path)
      )
   );
   assert.equal(put.mock.calls[0].arguments[0], WAREHOUSE_AUTOMATION.path);
   assert.ok(
      state.storageKey.value.startsWith('warehouse-automation-deliveries:')
   );
});
