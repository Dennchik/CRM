import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, ref } from 'vue';
import { AxiosError } from 'axios';

registerHooks({
   resolve(specifier, context, next) {
      const target = specifier.startsWith('@/')
         ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href
         : specifier === './workspace'
           ? './workspace.ts'
           : specifier;
      return next(target, context);
   },
});
globalThis.localStorage = {
   getItem: () => null,
   setItem() {},
   removeItem() {},
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useProductAccessStore } =
   await import('../src/modules/platform/productAccess.ts');
const { useWorkspacePreferences } =
   await import('../src/modules/dashboard/useWorkspacePreferences.ts');
const { useTaskWorkspace } =
   await import('../src/modules/dashboard/useTaskWorkspace.ts');
const { defaultWorkspace, cloneWorkspace } =
   await import('../src/modules/dashboard/workspace.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const response = (version = 1) => ({
   data: { version, layout: defaultWorkspace() },
});
const deferred = () => {
   let resolve;
   const promise = new Promise((r) => {
      resolve = r;
   });
   return { promise, resolve };
};
function setup(t) {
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
   const scope = effectScope();
   t.after(() => {
      scope.stop();
      disposePinia(pinia);
   });
   return { auth, run: (fn) => scope.run(fn) };
}

test('загрузка и сохранение используют организацию сессии и ожидаемую версию', async (t) => {
   const get = t.mock.method(api, 'get', async () => response(3));
   const put = t.mock.method(api, 'put', async () => response(4));
   const { run } = setup(t);
   const state = run(useWorkspacePreferences);
   assert.equal(await state.save(defaultWorkspace()), false);
   await tick();
   assert.equal(await state.save(defaultWorkspace()), true);
   assert.equal(get.mock.calls[0].arguments[1].headers['X-Tenant-ID'], 'a');
   assert.equal(put.mock.calls[0].arguments[1].expected_version, 3);
   assert.equal(put.mock.calls[0].arguments[2].headers['X-Tenant-ID'], 'a');
   assert.equal(state.preference.value.version, 4);
});

test('ошибка чтения не позволяет случайно перезаписать настройки значениями по умолчанию', async (t) => {
   t.mock.method(api, 'get', async () => {
      throw new Error('offline');
   });
   const put = t.mock.method(api, 'put', async () => response());
   const { run } = setup(t);
   const state = run(useWorkspacePreferences);
   await tick();
   assert.equal(state.ready.value, false);
   assert.ok(state.error.value);
   assert.equal(await state.save(defaultWorkspace()), false);
   assert.equal(put.mock.callCount(), 0);
});

test('смена организации отменяет запрос и игнорирует запоздалый ответ', async (t) => {
   const old = deferred();
   const current = deferred();
   const get = t.mock.method(api, 'get', (_path, options) =>
      options.headers['X-Tenant-ID'] === 'a' ? old.promise : current.promise
   );
   const { auth, run } = setup(t);
   const state = run(useWorkspacePreferences);
   auth.tenantId = 'b';
   assert.equal(state.ready.value, false);
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   old.resolve(response(99));
   await tick();
   assert.equal(state.preference.value.version, 0);
   current.resolve(response(2));
   await tick();
   assert.equal(state.preference.value.version, 2);
});

test('ответ сохранения прежнего пользователя не попадает новому пользователю', async (t) => {
   t.mock.method(api, 'get', async () => response(1));
   const old = deferred();
   t.mock.method(api, 'put', () => old.promise);
   const { auth, run } = setup(t);
   const state = run(useWorkspacePreferences);
   await tick();
   const saving = state.save(defaultWorkspace());
   auth.user = { ...auth.user, id: 'other' };
   await tick();
   old.resolve(response(99));
   assert.equal(await saving, false);
   assert.equal(state.preference.value.version, 1);
   assert.equal(state.saving.value, false);
});

test('конфликт версии сохраняет текущие настройки и блокирует повторную запись до чтения', async (t) => {
   t.mock.method(api, 'get', async () => response(3));
   const put = t.mock.method(api, 'put', async () => {
      throw new AxiosError('conflict', '', undefined, undefined, {
         status: 409,
      });
   });
   const { run } = setup(t);
   const state = run(useWorkspacePreferences);
   await tick();
   const draft = cloneWorkspace(state.preference.value.layout);
   draft.task_scope = 'all';
   assert.equal(await state.save(draft), false);
   assert.equal(state.conflict.value, true);
   assert.equal(state.preference.value.version, 3);
   assert.equal(draft.task_scope, 'all');
   assert.equal(await state.save(draft), false);
   assert.equal(put.mock.callCount(), 1);
   await state.load();
   assert.equal(state.conflict.value, false);
});

test('выход сразу очищает личные настройки', async (t) => {
   t.mock.method(api, 'get', async () => response(3));
   const { auth, run } = setup(t);
   const state = run(useWorkspacePreferences);
   await tick();
   auth.token = null;
   assert.equal(state.ready.value, false);
   assert.equal(state.preference.value.version, 0);
});

function taskSetup(t, permission = true) {
   const context = setup(t);
   const access = useProductAccessStore();
   t.mock.method(access, 'canOpen', () => permission);
   const view = ref(defaultWorkspace());
   const state = context.run(() =>
      useTaskWorkspace(
         () => view.value,
         () => true
      )
   );
   return { ...context, state, view };
}
const task = (id = 'one', status = 'open') => ({
   id,
   status,
   title: id,
   archived_at: null,
});

test('недоступный продукт не запрашивает задачи', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({ data: [] }));
   const { state } = taskSetup(t, false);
   await tick();
   assert.equal(state.available.value, false);
   assert.equal(
      get.mock.calls.filter(({ arguments: args }) =>
         args[0].startsWith('/tasks')
      ).length,
      0
   );
});

test('личный список включает все роли участия, 10 задач и незавершённые состояния', async (t) => {
   const get = t.mock.method(api, 'get', async (path) =>
      path === '/tasks' ? { data: { items: [task()], total: 1 } } : { data: [] }
   );
   const { state } = taskSetup(t);
   await tick();
   const options = get.mock.calls.find(
      ({ arguments: args }) => args[0] === '/tasks'
   ).arguments[1];
   assert.deepEqual(options.params.getAll('roles'), [
      'doer',
      'helper',
      'assigner',
      'observer',
   ]);
   assert.equal(options.params.get('limit'), '10');
   assert.ok(!options.params.getAll('status').includes('done'));
   assert.equal(state.rows.value[0].id, 'one');
});

test('выбор другой задачи игнорирует запоздалый ответ первой карточки', async (t) => {
   const late = deferred();
   t.mock.method(api, 'get', async (path) =>
      path === '/tasks/old'
         ? late.promise
         : path === '/tasks/new'
           ? { data: task('new') }
           : path === '/tasks'
             ? { data: { items: [], total: 0 } }
             : { data: [] }
   );
   const { state } = taskSetup(t);
   await tick();
   const old = state.select('old');
   await state.select('new');
   late.resolve({ data: task('old') });
   await old;
   assert.equal(state.selected.value.id, 'new');
});

test('смена организации сразу очищает список и карточку, ответ записи игнорируется', async (t) => {
   const late = deferred();
   t.mock.method(api, 'get', async (path) =>
      path === '/tasks/one'
         ? { data: task() }
         : path === '/tasks'
           ? { data: { items: [task()], total: 1 } }
           : { data: [] }
   );
   t.mock.method(api, 'patch', () => late.promise);
   const { auth, state } = taskSetup(t);
   await tick();
   await state.select('one');
   const writing = state.changeStatus('done');
   auth.tenantId = 'b';
   assert.deepEqual(state.rows.value, []);
   assert.equal(state.selected.value, null);
   assert.equal(state.saving.value, false);
   late.resolve({ data: task('one', 'done') });
   assert.equal(await writing, false);
   assert.equal(state.selected.value, null);
});

test('команда завершения отправляет только статус, блокируя повторную отправку', async (t) => {
   const late = deferred();
   t.mock.method(api, 'get', async (path) =>
      path === '/tasks/one'
         ? { data: task() }
         : path === '/tasks'
           ? { data: { items: [task()], total: 1 } }
           : { data: [] }
   );
   const patch = t.mock.method(api, 'patch', () => late.promise);
   const { state } = taskSetup(t);
   await tick();
   await state.select('one');
   const writing = state.changeStatus('done');
   assert.equal(await state.changeStatus('done'), false);
   assert.deepEqual(patch.mock.calls[0].arguments[1], { status: 'done' });
   late.resolve({ data: task('one', 'done') });
   assert.equal(await writing, true);
   assert.equal(state.selected.value.status, 'done');
});

test('поиск, фильтр и пагинация передаются серверу; переход за границы блокируется', async (t) => {
   const get = t.mock.method(api, 'get', async (path) =>
      path === '/tasks'
         ? { data: { items: [task()], total: 21 } }
         : { data: [] }
   );
   const { state, view } = taskSetup(t);
   await tick();
   state.page(-1);
   assert.equal(state.offset.value, 0);
   state.page(1);
   await tick();
   assert.equal(state.offset.value, 10);
   state.find('  пример  ');
   view.value.task_scope = 'all';
   view.value.task_filter = 'done';
   await tick();
   const options = get.mock.calls
      .filter(({ arguments: args }) => args[0] === '/tasks')
      .at(-1).arguments[1];
   assert.equal(options.params.get('search'), 'пример');
   assert.equal(options.params.get('offset'), '0');
   assert.deepEqual(options.params.getAll('roles'), []);
   assert.deepEqual(options.params.getAll('status'), ['done']);
});

test('черновик личного вида не изменяет сохранённый объект', () => {
   const original = defaultWorkspace();
   const draft = cloneWorkspace(original);
   draft.task_scope = 'all';
   assert.equal(original.task_scope, 'mine');
});
