import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { AxiosError } from 'axios';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, ref } from 'vue';
registerHooks({
   resolve(specifier, context, next) {
      return next(
         specifier.startsWith('@/')
            ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href
            : specifier === './workspace'
              ? './workspace.ts'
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
const { useChatWorkspace } =
   await import('../src/modules/dashboard/useChatWorkspace.ts');
const { useDiscussionTimeline } =
   await import('../src/modules/dashboard/useDiscussionTimeline.ts');
const { useDiscussionIndex } =
   await import('../src/modules/dashboard/useDiscussionIndex.ts');
const { useWorkspacePreferences } =
   await import('../src/modules/dashboard/useWorkspacePreferences.ts');
const { defaultWorkspace } =
   await import('../src/modules/dashboard/workspace.ts');
const { fittingWorkspaceNavigation } =
   await import('../src/modules/dashboard/headerNavigation.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const pending = () => {
   let resolve;
   const promise = new Promise((r) => (resolve = r));
   return { promise, resolve };
};
function setup(t, available = true) {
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
   t.mock.method(
      access,
      'canOpen',
      (product) => available && product === 'messenger'
   );
   t.mock.method(access, 'hasCapability', () => false);
   t.mock.method(access, 'hasProduct', () => true);
   const scope = effectScope(),
      id = ref('');
   t.after(() => {
      scope.stop();
      disposePinia(pinia);
   });
   return { auth, id, run: (fn) => scope.run(fn) };
}
const chat = (id) => ({
   id,
   kind: 'group',
   title: id,
   member_count: 2,
   can_send: true,
   can_manage: true,
   version: 1,
   is_archived: false,
   updated_at: '2027-01-01T10:00:00Z',
});

test('личные чаты доступны без продукта задач и запрашиваются страницами по 10', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => ({
      data:
         path === '/messenger/chats' ? { items: [chat('one')], total: 1 } : [],
   }));
   const { run, id } = setup(t);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value
      )
   );
   await tick();
   assert.equal(state.rows.value[0].id, 'one');
   assert.equal(state.available.value, true);
   assert.equal(
      get.mock.calls.find((c) => c.arguments[0] === '/messenger/chats')
         .arguments[1].params.limit,
      10
   );
   assert.equal(
      get.mock.calls.some((c) => c.arguments[0].startsWith('/tasks')),
      false
   );
});
test('отключённый мессенджер не обращается к его таблицам через программный интерфейс', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({ data: [] }));
   const { run, id } = setup(t, false);
   run(() =>
      useChatWorkspace(
         () => true,
         () => id.value
      )
   );
   await tick();
   assert.equal(
      get.mock.calls.some((c) => c.arguments[0].startsWith('/messenger')),
      false
   );
});
test('ответ старого чата после выбора другого не меняет карточку и участников', async (t) => {
   const old = pending();
   t.mock.method(api, 'get', async (path) => {
      if (path === '/messenger/chats/one') return old.promise;
      if (path.endsWith('/members')) return { data: [] };
      return {
         data:
            path === '/messenger/chats' ? { items: [], total: 0 } : chat('two'),
      };
   });
   const { run, id } = setup(t);
   id.value = 'one';
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value
      )
   );
   id.value = 'two';
   await tick();
   old.resolve({ data: chat('one') });
   await tick();
   assert.equal(state.chat.value.id, 'two');
});
test('смена организации очищает личную переписку и игнорирует запоздалый список', async (t) => {
   const old = pending();
   t.mock.method(api, 'get', async (path, options) =>
      path === '/messenger/chats' && options.headers['X-Tenant-ID'] === 'a'
         ? old.promise
         : { data: path === '/messenger/chats' ? { items: [], total: 0 } : [] }
   );
   const { run, id, auth } = setup(t);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value
      )
   );
   auth.tenantId = 'b';
   await tick();
   old.resolve({ data: { items: [chat('secret')], total: 1 } });
   await tick();
   assert.deepEqual(state.rows.value, []);
});
test('повторная команда создания блокируется, ответ прежнего контекста игнорируется', async (t) => {
   t.mock.method(api, 'get', async () => ({ data: { items: [], total: 0 } }));
   const write = pending();
   const request = t.mock.method(api, 'request', () => write.promise);
   const { run, id, auth } = setup(t);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value
      )
   );
   const first = state.command('/groups', 'post', {
      name: 'Группа',
      member_ids: ['peer'],
   });
   assert.equal(await state.command('/groups', 'post', {}), null);
   auth.tenantId = 'b';
   write.resolve({ data: chat('created') });
   assert.equal(await first, null);
   assert.equal(request.mock.calls.length, 1);
});
test('переписка мессенджера использует собственные права и адрес, без прав задач', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => ({
      data: path.endsWith('/timeline')
         ? {
              items: [],
              can_send: true,
              has_more: false,
              attention: {
                 read_position: 0,
                 unread_count: 0,
                 mention_count: 0,
              },
           }
         : [],
   }));
   const { run, id } = setup(t);
   id.value = 'one';
   const state = run(() =>
      useDiscussionTimeline(
         () => id.value,
         () => 'messenger/chats'
      )
   );
   await tick();
   assert.equal(state.canSend.value, true);
   assert.equal(state.attentionAvailable.value, true);
   assert.ok(
      get.mock.calls.some(
         (c) => c.arguments[0] === '/messenger/chats/one/timeline'
      )
   );
});
test('Все использует курсор общей страницы и возвращается на прежнюю страницу', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => ({
      data:
         path === '/workspace/discussions'
            ? { items: [], total: 25, next_cursor: 'next-position' }
            : [],
   }));
   const { run } = setup(t);
   const state = run(() => useDiscussionIndex(() => true));
   await tick();
   state.page(1);
   await tick();
   let calls = get.mock.calls.filter(
      (c) => c.arguments[0] === '/workspace/discussions'
   );
   assert.equal(calls.at(-1).arguments[1].params.cursor, 'next-position');
   assert.equal(calls.at(-1).arguments[1].params.offset, undefined);
   state.page(-1);
   await tick();
   calls = get.mock.calls.filter(
      (c) => c.arguments[0] === '/workspace/discussions'
   );
   assert.equal(calls.at(-1).arguments[1].params.cursor, undefined);
});
test('меню и рабочий стол разделяют настройки и ожидаемую версию', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => ({
      data:
         path === '/platform/workspace-preferences'
            ? { version: 7, layout: defaultWorkspace() }
            : [],
   }));
   t.mock.method(api, 'put', async () => ({
      data: {
         version: 8,
         layout: { ...defaultWorkspace(), header_hidden: ['feed'] },
      },
   }));
   const { run } = setup(t);
   const header = run(useWorkspacePreferences),
      desktop = run(useWorkspacePreferences);
   await tick();
   assert.equal(
      get.mock.calls.filter(
         (c) => c.arguments[0] === '/platform/workspace-preferences'
      ).length,
      1
   );
   assert.equal(
      await header.save({ ...defaultWorkspace(), header_hidden: ['feed'] }),
      true
   );
   assert.equal(desktop.preference.value.version, 8);
   assert.deepEqual(desktop.preference.value.layout.header_hidden, ['feed']);
});
test('переполнение оставляет место под Ещё и не выходит за ширину', () => {
   assert.equal(fittingWorkspaceNavigation([100, 100, 100], 270, 60), 2);
   assert.equal(fittingWorkspaceNavigation([100], 40, 60), 0);
});

test('каналы используют отдельный список и общую защищённую ленту', async (t) => {
   const get = t.mock.method(api, 'get', async (path) => ({
      data:
         path === '/messenger/channels'
            ? { items: [{ ...chat('channel'), kind: 'channel' }], total: 1 }
            : [],
   }));
   const { run, id } = setup(t);
   t.mock.method(useProductAccessStore(), 'hasCapability', () => true);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value,
         () => true
      )
   );
   await tick();
   assert.equal(state.rows.value[0].kind, 'channel');
   assert.equal(
      get.mock.calls.find((c) => c.arguments[0] === '/messenger/channels')
         .arguments[1].params.limit,
      10
   );
});
test('старая версия мессенджера не запрашивает каналы', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({ data: [] }));
   const { run, id } = setup(t);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value,
         () => true
      )
   );
   await tick();
   assert.equal(state.available.value, false);
   assert.equal(
      get.mock.calls.some((c) => c.arguments[0] === '/messenger/channels'),
      false
   );
});
test('создание канала и смена роли используют явный ресурс каналов', async (t) => {
   t.mock.method(api, 'get', async () => ({ data: { items: [], total: 0 } }));
   const request = t.mock.method(api, 'request', async () => ({
      data: chat('channel'),
   }));
   const { run, id } = setup(t);
   t.mock.method(useProductAccessStore(), 'hasCapability', () => true);
   const state = run(() =>
      useChatWorkspace(
         () => true,
         () => id.value,
         () => true
      )
   );
   await state.command(
      '',
      'post',
      { name: 'Канал', member_ids: [] },
      'channels'
   );
   assert.equal(request.mock.calls[0].arguments[0].url, '/messenger/channels');
   await state.command(
      '/channel/members/role',
      'put',
      { user_id: 'peer', role: 'editor', version: 2 },
      'channels'
   );
   assert.equal(
      request.mock.calls[1].arguments[0].url,
      '/messenger/channels/channel/members/role'
   );
});
test('подписчик не отправляет публикацию при запрете сервера', async (t) => {
   t.mock.method(api, 'get', async (path) => ({
      data: path.endsWith('/timeline')
         ? { items: [], can_send: false, has_more: false }
         : [],
   }));
   const post = t.mock.method(api, 'post', async () => ({ data: {} }));
   const { run, id } = setup(t);
   id.value = 'channel';
   const state = run(() =>
      useDiscussionTimeline(
         () => id.value,
         () => 'messenger/chats'
      )
   );
   await tick();
   state.draft.value = 'Не отправлять';
   await state.send();
   assert.equal(state.canSend.value, false);
   assert.equal(post.mock.calls.length, 0);
   assert.equal(state.draft.value, 'Не отправлять');
});

test('понижение редактора сохраняет историю и черновик после отказа публикации', async (t) => {
   let canSend = true;
   const entry = {
      id: 'publication',
      position: 1,
      kind: 'message',
      body: 'История канала',
      author_id: 'peer',
      event_data: {},
      mentions: [],
   };
   t.mock.method(api, 'get', async (path) => ({
      data: path.endsWith('/timeline')
         ? { items: [entry], can_send: canSend, has_more: false }
         : [],
   }));
   t.mock.method(api, 'post', async () => {
      canSend = false;
      throw new AxiosError('Отказ', 'ERR_BAD_REQUEST', undefined, undefined, {
         status: 403,
         data: {
            error: {
               code: 'channel_publication_forbidden',
               message: 'Публикации недоступны',
            },
         },
      });
   });
   const { run, id } = setup(t);
   id.value = 'channel';
   const state = run(() =>
      useDiscussionTimeline(
         () => id.value,
         () => 'messenger/chats'
      )
   );
   await tick();
   state.draft.value = 'Не потерять текст';
   await state.send();
   await tick();
   assert.equal(state.canSend.value, false);
   assert.equal(state.entries.value[0].id, 'publication');
   assert.equal(state.draft.value, 'Не потерять текст');
});
