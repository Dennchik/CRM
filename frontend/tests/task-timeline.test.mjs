import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, ref } from 'vue';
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
const { useProductAccessStore } =
   await import('../src/modules/platform/productAccess.ts');
const { useDiscussionTimeline } =
   await import('../src/modules/dashboard/useDiscussionTimeline.ts');
const { useTaskTimeline } =
   await import('../src/modules/dashboard/useTaskTimeline.ts');
const { eventDescription, mergeTimeline } =
   await import('../src/modules/tasks/timeline.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
function deferred() {
   let resolve;
   const promise = new Promise((r) => {
      resolve = r;
   });
   return { promise, resolve };
}
const entry = (position, task_id = 'one') => ({
   id: `entry-${position}`,
   position,
   task_id,
   kind: 'message',
   author_id: 'user',
   author_name: 'Участник',
   body: 'Текст',
   client_message_id: `message-${position}`,
   event_code: null,
   event_data: {},
   created_at: '2027-01-01T10:00:00Z',
});
const page = (items = [], can_send = true, has_more = false) => ({
   data: { items, can_send, has_more },
});
function setup(t, writable = true, attention = false) {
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
   const access = useProductAccessStore();
   t.mock.method(access, 'hasCapability', () => attention);
   t.mock.method(
      access,
      'canOpen',
      (_product, permission) => permission === 'task.view' || writable
   );
   const scope = effectScope();
   const id = ref('one');
   const state = scope.run(() => useTaskTimeline(() => id.value));
   t.after(() => {
      scope.stop();
      disposePinia(pinia);
   });
   return { auth, id, state };
}
function mockRead(t, read = () => page()) {
   return t.mock.method(api, 'get', async (path, options) =>
      path.endsWith('/timeline') ? read(path, options) : { data: [] }
   );
}

test('загрузка ленты и авторизованный контекст', async (t) => {
   const get = mockRead(t, () => page([entry(10)]));
   const { state } = setup(t);
   await tick();
   assert.equal(state.entries.value[0].position, 10);
   assert.equal(state.canSend.value, true);
   assert.equal(
      get.mock.calls.find((call) => call.arguments[0].endsWith('/timeline'))
         .arguments[1].headers['X-Tenant-ID'],
      'a'
   );
});

test('переключение задачи игнорирует старый ответ и сохраняет черновик диалога', async (t) => {
   const late = deferred();
   mockRead(t, (path) =>
      path === '/tasks/one/timeline' ? late.promise : page([entry(20, 'two')])
   );
   const { id, state } = setup(t);
   state.draft.value = 'Не потерять';
   id.value = 'two';
   assert.equal(state.draft.value, '');
   await tick();
   late.resolve(page([entry(1)]));
   await tick();
   assert.deepEqual(
      state.entries.value.map((row) => row.position),
      [20]
   );
   id.value = 'one';
   assert.equal(state.draft.value, 'Не потерять');
});

test('смена организации немедленно убирает текст, ленту и разрешение отправки', async (t) => {
   const late = deferred();
   mockRead(t, (_path, options) =>
      options.headers['X-Tenant-ID'] === 'a' ? page([entry(10)]) : late.promise
   );
   const { auth, state } = setup(t);
   await tick();
   state.draft.value = 'Личный черновик';
   auth.tenantId = 'b';
   assert.equal(state.draft.value, '');
   assert.deepEqual(state.entries.value, []);
   assert.equal(state.canSend.value, false);
   late.resolve(page());
});

test('отправка блокирует дубль и очищает текст только после ответа сервера', async (t) => {
   mockRead(t);
   const late = deferred();
   const post = t.mock.method(api, 'post', () => late.promise);
   const { state } = setup(t);
   await tick();
   state.draft.value = '  Привет  ';
   const sending = state.send();
   assert.equal(state.draft.value, '  Привет  ');
   assert.equal(await state.send(), false);
   const payload = post.mock.calls[0].arguments[1];
   assert.equal(payload.body, 'Привет');
   assert.match(payload.client_message_id, /^[0-9a-f-]{36}$/);
   late.resolve({
      data: { ...entry(12), client_message_id: payload.client_message_id },
   });
   assert.equal(await sending, true);
   assert.equal(state.draft.value, '');
   assert.equal(post.mock.callCount(), 1);
});

test('после сетевой ошибки повтор использует прежний идентификатор', async (t) => {
   mockRead(t);
   let count = 0;
   const post = t.mock.method(api, 'post', async (_path, payload) => {
      if (++count === 1) throw new Error('connection lost');
      return {
         data: { ...entry(12), client_message_id: payload.client_message_id },
      };
   });
   const { state } = setup(t);
   await tick();
   state.draft.value = 'Привет';
   assert.equal(await state.send(), false);
   assert.equal(state.draft.value, 'Привет');
   assert.equal(await state.send(), true);
   assert.equal(
      post.mock.calls[0].arguments[1].client_message_id,
      post.mock.calls[1].arguments[1].client_message_id
   );
});

test('подтверждение своей отправки не пропускает чужое сообщение перед ней', async (t) => {
   const get = mockRead(t, (_path, options) =>
      options.params.after === 10
         ? page([entry(11), entry(12)])
         : page([entry(10)])
   );
   t.mock.method(api, 'post', async () => ({ data: entry(12) }));
   const { state } = setup(t);
   await tick();
   state.draft.value = 'Сообщение';
   await state.send();
   await state.load('new');
   assert.deepEqual(
      state.entries.value.map((row) => row.position),
      [10, 11, 12]
   );
   assert.equal(
      get.mock.calls
         .filter((call) => call.arguments[0].endsWith('/timeline'))
         .at(-1).arguments[1].params.after,
      10
   );
});

test('предыдущая страница использует курсор начала и не меняет курсор новых записей', async (t) => {
   const get = mockRead(t, (_path, options) =>
      options.params.before
         ? page([entry(8), entry(9)], true, false)
         : page([entry(10)], true, true)
   );
   const { state } = setup(t);
   await tick();
   await state.load('older');
   assert.deepEqual(
      state.entries.value.map((row) => row.position),
      [8, 9, 10]
   );
   assert.equal(state.hasOlder.value, false);
   await state.load('new');
   assert.equal(
      get.mock.calls
         .filter((call) => call.arguments[0].endsWith('/timeline'))
         .at(-1).arguments[1].params.after,
      10
   );
});

test('потеря доступа очищает обсуждение и запрещает отправку', async (t) => {
   let denied = false;
   mockRead(t, () => {
      if (denied)
         throw new AxiosError('denied', '', undefined, undefined, {
            status: 403,
         });
      return page([entry(10)]);
   });
   const { state } = setup(t);
   await tick();
   denied = true;
   await state.load('new');
   assert.deepEqual(state.entries.value, []);
   assert.equal(state.canSend.value, false);
});

test('чтение не предоставляет право отправлять', async (t) => {
   mockRead(t);
   const post = t.mock.method(api, 'post', async () => ({ data: entry(1) }));
   const { state } = setup(t, false);
   await tick();
   state.draft.value = 'Привет';
   assert.equal(await state.send(), false);
   assert.equal(post.mock.callCount(), 0);
});

test('единая лента упорядочена, повторные записи объединяются, действия подписаны по-русски', () => {
   assert.deepEqual(
      mergeTimeline([entry(12)], [entry(11), entry(12)]).map(
         (row) => row.position
      ),
      [11, 12]
   );
   const text = eventDescription({
      event_code: 'task.updated',
      event_data: {
         fields: ['status', 'due_date'],
         changes: {
            status: { before: 'open', after: 'done' },
            due_date: { before: null, after: '2027-01-10' },
         },
      },
   });
   assert.match(text, /Новая → Выполнена/);
   assert.match(text, /10.01.2027/);
});

test('прочтение подтверждает загруженную ленту, собственный ответ не пропускает чужие сообщения', async (t) => {
   mockRead(t, () => page([entry(10)]));
   const put = t.mock.method(api, 'put', async (_path, payload) => ({
      data: {
         read_position: payload.position,
         unread_count: 0,
         mention_count: 0,
      },
   }));
   t.mock.method(api, 'post', async () => ({ data: entry(12) }));
   const { state } = setup(t, true, true);
   await tick();
   state.draft.value = 'Ответ';
   await state.send();
   await state.markRead();
   assert.equal(put.mock.calls[0].arguments[1].position, 10);
   assert.equal(state.attention.value.read_position, 10);
   await state.markRead();
   assert.equal(put.mock.callCount(), 1);
});

test('серверная отметка прочтения другого устройства не откатывается старым ответом ленты', async (t) => {
   let data = {
      ...page([entry(10)]).data,
      attention: { read_position: 5, unread_count: 3, mention_count: 1 },
   };
   mockRead(t, () => ({ data }));
   t.mock.method(api, 'put', async () => ({
      data: { read_position: 20, unread_count: 0, mention_count: 0 },
   }));
   const { state } = setup(t, true, true);
   await tick();
   await state.markRead();
   data = { ...data, items: [entry(11)] };
   await state.load('new');
   assert.equal(state.attention.value.read_position, 20);
   assert.equal(state.attention.value.unread_count, 0);
});

test('запоздалое прочтение прежней организации не меняет счётчики новой', async (t) => {
   mockRead(t, () => page([entry(10)]));
   const late = deferred();
   t.mock.method(api, 'put', () => late.promise);
   const { state, auth } = setup(t, true, true);
   await tick();
   const pending = state.markRead();
   auth.tenantId = 'b';
   late.resolve({
      data: { read_position: 100, unread_count: 0, mention_count: 0 },
   });
   await pending;
   assert.equal(state.attention.value.read_position, 0);
});

test('упоминания сохраняются с черновиком задачи и очищаются при смене пользователя', async (t) => {
   mockRead(t);
   const { state, id, auth } = setup(t, true, true);
   await tick();
   state.addMention({ user_id: 'other', name: 'Сотрудник' });
   state.addMention({ user_id: 'other', name: 'Сотрудник' });
   assert.equal(state.mentions.value.length, 1);
   id.value = 'two';
   assert.equal(state.mentions.value.length, 0);
   id.value = 'one';
   assert.equal(state.mentions.value[0].user_id, 'other');
   auth.tenantId = 'b';
   assert.equal(state.mentions.value.length, 0);
});

test('изменение адресатов после ошибки отправки создаёт новый ключ команды', async (t) => {
   mockRead(t);
   const post = t.mock.method(api, 'post', async () => {
      throw new Error('network');
   });
   const { state } = setup(t, true, true);
   await tick();
   state.draft.value = 'Посмотри';
   state.addMention({ user_id: 'other', name: 'Коллега' });
   await state.send();
   const first = post.mock.calls[0].arguments[1];
   assert.deepEqual(first.mention_ids, ['other']);
   await state.send();
   assert.equal(
      post.mock.calls[1].arguments[1].client_message_id,
      first.client_message_id
   );
   state.removeMention('other');
   await state.send();
   assert.notEqual(
      post.mock.calls[2].arguments[1].client_message_id,
      first.client_message_id
   );
});

test('старая версия продукта не получает новые команды прочтения и поля отправки', async (t) => {
   mockRead(t, () => page([entry(10)]));
   const put = t.mock.method(api, 'put', async () => {
      throw new Error('unexpected');
   });
   const post = t.mock.method(api, 'post', async () => ({ data: entry(11) }));
   const { state } = setup(t);
   await tick();
   await state.markRead();
   state.draft.value = 'Обычный текст';
   await state.send();
   assert.equal(put.mock.callCount(), 0);
   assert.equal('mention_ids' in post.mock.calls[0].arguments[1], false);
});

test('чат проекта использует отдельные адреса и не смешивает черновик с задачей того же идентификатора', async (t) => {
   const get = t.mock.method(api, 'get', async (path) =>
      path.endsWith('/timeline') ? page([entry(10)]) : { data: [] }
   );
   const { auth } = setup(t, true, true);
   const resource = ref('task-projects');
   const scope = effectScope();
   t.after(() => scope.stop());
   const state = scope.run(() =>
      useDiscussionTimeline(
         () => 'same',
         () => resource.value
      )
   );
   await tick();
   state.draft.value = 'Черновик проекта';
   resource.value = 'tasks';
   await tick();
   assert.equal(state.draft.value, '');
   state.draft.value = 'Черновик задачи';
   resource.value = 'task-projects';
   await tick();
   assert.equal(state.draft.value, 'Черновик проекта');
   assert.ok(
      get.mock.calls.some(
         (call) => call.arguments[0] === '/task-projects/same/timeline'
      )
   );
   auth.tenantId = 'b';
   assert.equal(state.draft.value, '');
});
