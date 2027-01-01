import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope } from 'vue';
import { AxiosError } from 'axios';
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
const { useListViews } = await import('../src/components/useListViews.ts');
const { viewQuery, applyViewQuery, viewFingerprint } =
   await import('../src/components/list-views.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const configuration = {
   query: { status: 'done' },
   columns: [{ key: 'title', visible: true, order: 0 }],
};
const view = (version = 1) => ({
   id: 'view',
   name: 'Название',
   scope: 'personal',
   version,
   configuration,
});
function setup(t, get) {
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
   const original = { get: api.get, request: api.request, delete: api.delete };
   api.get =
      get ?? (async () => ({ data: { items: [view()], can_share: false } }));
   const scope = effectScope();
   const controller = scope.run(() => useListViews(() => 'tasks'));
   t.after(() => {
      scope.stop();
      Object.assign(api, original);
      disposePinia(pinia);
   });
   return { auth, controller };
}
test('Снимок адреса ограничен условиями конкретного списка', () => {
   assert.deepEqual(
      viewQuery('tasks', {
         search: 'Поиск',
         status: 'done',
         page: '9',
         tenant_id: 'a',
         next: '/admin',
         roles: ['doer'],
      }),
      { search: 'Поиск', status: 'done' }
   );
   assert.deepEqual(viewQuery('companies', { status: 'done', search: 'Имя' }), {
      search: 'Имя',
   });
});
test('Применение сбрасывает страницу и старые условия, сохраняет остальные параметры', () => {
   assert.deepEqual(
      applyViewQuery(
         'tasks',
         { search: 'Старый', page: '4', sort: 'title', custom: 'ok' },
         { status: 'done', page: '50', tenant_id: 'b' }
      ),
      { custom: 'ok', status: 'done' }
   );
});
test('Сравнение не зависит от порядка ключей условий', () => {
   assert.equal(
      viewFingerprint({ ...configuration, query: { a: '1', b: '2' } }),
      viewFingerprint({ ...configuration, query: { b: '2', a: '1' } })
   );
});
test('Смена организации очищает список сразу и игнорирует запоздалый ответ', async (t) => {
   const waits = [];
   const { auth, controller } = setup(
      t,
      () => new Promise((resolve) => waits.push(resolve))
   );
   auth.tenantId = 'b';
   assert.deepEqual(controller.items.value, []);
   waits[0]({ data: { items: [view()], can_share: true } });
   await tick();
   assert.deepEqual(controller.items.value, []);
   assert.equal(controller.canShare.value, false);
   waits[1]({ data: { items: [], can_share: false } });
   await tick();
   assert.equal(controller.ready.value, true);
});
test('Личный вариант передаёт серверу снимок без идентификаторов владельца', async (t) => {
   const { controller } = setup(t);
   await tick();
   let sent;
   api.request = async (options) => {
      sent = options;
      return { data: view() };
   };
   assert.ok(await controller.save('Название', configuration, 'personal'));
   assert.deepEqual(sent.data, {
      name: 'Название',
      configuration,
      scope: 'personal',
   });
   assert.equal(sent.headers['X-Tenant-ID'], 'a');
});
test('Участник не отправляет создание общего представления', async (t) => {
   const { controller } = setup(t);
   await tick();
   api.request = () => {
      throw new Error('Не должен вызываться');
   };
   assert.equal(
      await controller.save('Название', configuration, 'shared'),
      null
   );
   assert.match(controller.error.value, /Нет права/);
});
test('Обновление передаёт исходную версию и не меняет область видимости', async (t) => {
   const { controller } = setup(t);
   await tick();
   let sent;
   api.request = async (options) => {
      sent = options;
      return { data: view(3) };
   };
   await controller.save('Название', configuration, 'personal', view(2));
   assert.equal(sent.method, 'put');
   assert.equal(sent.data.expected_version, 2);
   assert.equal('scope' in sent.data, false);
});
test('Позднее сохранение не возвращает данные прежней организации', async (t) => {
   const { auth, controller } = setup(t);
   await tick();
   let resolve;
   api.request = () => new Promise((r) => (resolve = r));
   const saving = controller.save('Название', configuration, 'personal');
   auth.tenantId = 'b';
   await tick();
   resolve({ data: { ...view(), id: 'old-tenant' } });
   assert.equal(await saving, null);
   assert.equal(
      controller.items.value.some((row) => row.id === 'old-tenant'),
      false
   );
});
test('Удаление передаёт версию и сохраняет остальные представления', async (t) => {
   const { controller } = setup(t);
   await tick();
   let sent;
   api.delete = async (...args) => {
      sent = args;
   };
   assert.equal(await controller.remove(view(4)), true);
   assert.equal(sent[1].params.expected_version, 4);
   assert.deepEqual(controller.items.value, []);
});

test('Позднее чтение не перезаписывает результат сохранения', async (t) => {
   const { controller } = setup(t);
   await tick();
   let resolve;
   api.get = () => new Promise((r) => (resolve = r));
   const reading = controller.load();
   api.request = async () => ({ data: view(2) });
   await controller.save('Название', configuration, 'personal', view());
   resolve({ data: { items: [view(1)], can_share: false } });
   await reading;
   assert.equal(controller.items.value[0].version, 2);
});

test('Отказ в доступе очищает ранее полученные личные настройки', async (t) => {
   const { controller } = setup(t);
   await tick();
   api.get = async () => {
      throw new AxiosError(
         'Forbidden',
         'ERR_BAD_REQUEST',
         undefined,
         undefined,
         { status: 403, data: { error: { message: 'Нет доступа' } } }
      );
   };
   await controller.load();
   assert.deepEqual(controller.items.value, []);
   assert.equal(controller.ready.value, false);
});
