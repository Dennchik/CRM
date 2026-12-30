import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createRenderer, nextTick, ref } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
registerHooks({
   resolve(specifier, context, nextResolve) {
      return nextResolve(
         specifier.startsWith('@/')
            ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href
            : specifier,
         context
      );
   },
});
const storage = new Map();
globalThis.localStorage = {
   getItem: (key) => storage.get(key) ?? null,
   setItem: (key, value) => storage.set(key, value),
   removeItem: (key) => storage.delete(key),
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useStockQuery } =
   await import('../src/modules/warehouse/composables/useStockQuery.ts');
const { useWarehouseEntity } =
   await import('../src/modules/warehouse/composables/useWarehouseEntity.ts');
const renderer = createRenderer({
   patchProp() {},
   insert() {},
   remove() {},
   setElementText() {},
   setText() {},
   createElement: () => ({}),
   createText: () => ({}),
   createComment: () => ({}),
   parentNode: () => null,
   nextSibling: () => null,
});
const tick = async () => {
   await new Promise((resolve) => setImmediate(resolve));
   await nextTick();
};
const deferred = () => {
   let resolve;
   const promise = new Promise((done) => {
      resolve = done;
   });
   return { promise, resolve };
};
function mount(t, factory) {
   const pinia = createPinia();
   setActivePinia(pinia);
   const auth = useAuthStore();
   auth.tenantId = 'organization-a';
   let state;
   const app = renderer.createApp({
      setup() {
         state = factory();
         return () => null;
      },
   });
   app.use(pinia);
   app.mount({});
   t.after(() => app.unmount());
   return { auth, state };
}

test('размер страницы меняет серверный limit, сбрасывает offset и отклоняет неподдерживаемые значения', async (t) => {
   const get = t.mock.method(api, 'get', async (_path, config) => ({
      data: {
         items: Array.from(
            {
               length: Math.min(config.params.limit, 12 - config.params.offset),
            },
            (_, index) => ({ id: String(config.params.offset + index) })
         ),
         total: 12,
      },
   }));
   const { state } = mount(t, () =>
      useStockQuery(() => ({ resource: 'documents', params: {} }))
   );
   await tick();
   assert.equal(state.pageSize.value, 10);
   assert.equal(get.mock.calls[0].arguments[1].params.limit, 10);
   state.setPageSize(10);
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.limit, 10);
   state.next();
   await tick();
   assert.equal(state.page.value, 2);
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 10);
   state.setPageSize(5);
   await tick();
   assert.equal(state.page.value, 1);
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 0);
   const calls = get.mock.callCount();
   state.setPageSize(7);
   assert.equal(get.mock.callCount(), calls);
});

test('журнал без общего числа запрашивает дополнительную строку и не показывает её дважды', async (t) => {
   const get = t.mock.method(api, 'get', async (_path, config) => ({
      data: Array.from(
         { length: config.params.offset === 0 ? config.params.limit : 1 },
         (_, index) => ({ id: String(config.params.offset + index) })
      ),
   }));
   const { state } = mount(t, () =>
      useStockQuery(() => ({ resource: 'movements', params: {} }))
   );
   await tick();
   state.setPageSize(5);
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.limit, 6);
   assert.equal(state.items.value.length, 5);
   assert.equal(state.hasMore.value, true);
   assert.equal(state.total.value, null);
   state.next();
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 5);
   assert.deepEqual(
      state.items.value.map((item) => item.id),
      ['5']
   );
   assert.equal(state.hasMore.value, false);
   state.previous();
   await tick();
   assert.equal(state.page.value, 1);
});

test('смена организации очищает таблицу и отменяет устаревший запрос', async (t) => {
   const first = deferred(),
      second = deferred();
   let calls = 0;
   const get = t.mock.method(api, 'get', () =>
      ++calls === 1 ? first.promise : second.promise
   );
   const { auth, state } = mount(t, () =>
      useStockQuery(() => ({ resource: 'balances', params: {} }))
   );
   auth.tenantId = 'organization-b';
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   assert.deepEqual(state.items.value, []);
   first.resolve({ data: { items: [{ id: 'old' }], total: 1 } });
   await tick();
   assert.deepEqual(state.items.value, []);
   second.resolve({ data: { items: [{ id: 'new' }], total: 1 } });
   await tick();
   assert.equal(state.items.value[0].id, 'new');
});

test('создание товара фиксирует организацию, блокирует двойное сохранение и игнорирует поздний ответ', async (t) => {
   const result = deferred();
   const post = t.mock.method(api, 'post', () => result.promise);
   const { auth, state } = mount(t, () =>
      useWarehouseEntity(
         () => 'product',
         () => ''
      )
   );
   state.form.value.name = 'Товар';
   state.form.value.sku = 'SKU';
   const saving = state.save();
   assert.equal(await state.save(), null);
   assert.equal(post.mock.callCount(), 1);
   assert.equal(
      post.mock.calls[0].arguments[2].headers['X-Tenant-ID'],
      'organization-a'
   );
   auth.tenantId = 'organization-b';
   result.resolve({
      data: {
         id: 'old',
         name: 'Товар',
         sku: 'SKU',
         unit: 'шт.',
         archived_at: null,
      },
   });
   assert.equal(await saving, null);
   assert.equal(state.entity.value, null);
   assert.equal(state.form.value.name, '');
   assert.equal(state.dirty.value, false);
});

test('неизвестный результат создания не допускает автоматический повтор', async (t) => {
   const post = t.mock.method(api, 'post', async () => {
      throw new Error('Обрыв соединения');
   });
   const { state } = mount(t, () =>
      useWarehouseEntity(
         () => 'warehouse',
         () => ''
      )
   );
   state.form.value.name = 'Склад';
   state.form.value.code = 'A';
   await state.save();
   assert.equal(state.uncertain.value, true);
   await state.save();
   assert.equal(post.mock.callCount(), 1);
});

test('существующая карточка загружается и сохраняется через PATCH без потери реквизитов', async (t) => {
   const entity = {
      id: 'warehouse-a',
      name: 'Первый',
      code: 'A',
      address: 'Адрес',
      description: 'Описание',
      archived_at: null,
   };
   t.mock.method(api, 'get', async () => ({ data: entity }));
   const patch = t.mock.method(api, 'patch', async (_path, data) => ({
      data: { ...entity, ...data },
   }));
   const { state } = mount(t, () =>
      useWarehouseEntity(
         () => 'warehouse',
         () => entity.id
      )
   );
   await tick();
   assert.equal(state.dirty.value, false);
   state.form.value.name = 'Второй';
   await state.save();
   assert.equal(
      patch.mock.calls[0].arguments[0],
      '/warehouse/warehouses/warehouse-a'
   );
   assert.equal(
      patch.mock.calls[0].arguments[2].headers['X-Tenant-ID'],
      'organization-a'
   );
   assert.equal(state.form.value.address, 'Адрес');
   assert.equal(state.dirty.value, false);
});

const { useStockCommands } =
   await import('../src/modules/warehouse/composables/useStockCommands.ts');
const draftDocument = (id = 'a') => ({
   id,
   number: id,
   version: 3,
   status: 'draft',
   kind: 'receipt',
});

test('повтор неизвестного проведения использует тот же ключ и исходную версию', async (t) => {
   let calls = 0;
   const post = t.mock.method(api, 'post', async () => {
      if (++calls === 1) throw new Error('Обрыв');
      return {};
   });
   const { state } = mount(t, () => useStockCommands());
   await state.run([draftDocument()], 'post', '');
   await state.run([draftDocument()], 'post', '');
   const first = post.mock.calls[0].arguments,
      second = post.mock.calls[1].arguments;
   assert.equal(first[0], '/warehouse/documents/a/post');
   assert.deepEqual(first[1], { expected_version: 3 });
   assert.equal(
      first[2].headers['Idempotency-Key'],
      second[2].headers['Idempotency-Key']
   );
   assert.equal(first[2].headers['X-Tenant-ID'], 'organization-a');
});

test('сторно требует проведённый исходный документ и непустую причину', async (t) => {
   const post = t.mock.method(api, 'post', async () => ({}));
   const { state } = mount(t, () => useStockCommands());
   assert.equal(
      await state.run([draftDocument()], 'reverse', 'Причина'),
      false
   );
   const posted = { ...draftDocument(), status: 'posted' };
   assert.equal(await state.run([posted], 'reverse', '  '), false);
   assert.equal(
      await state.run([{ ...posted, kind: 'reversal' }], 'reverse', 'Причина'),
      false
   );
   assert.equal(post.mock.callCount(), 0);
   await state.run([posted], 'reverse', '  Пересчёт  ');
   assert.deepEqual(post.mock.calls[0].arguments[1], {
      expected_version: 3,
      reason: 'Пересчёт',
   });
});

test('групповая команда прекращает отправку после ошибки и сообщает частичный результат', async (t) => {
   let calls = 0;
   const post = t.mock.method(api, 'post', async () => {
      if (++calls === 2) throw new Error('Отказ');
      return {};
   });
   const { state } = mount(t, () => useStockCommands());
   await state.run(
      [draftDocument('a'), draftDocument('b'), draftDocument('c')],
      'post',
      ''
   );
   assert.equal(post.mock.callCount(), 2);
   assert.equal(state.messages.value[0], 'Выполнено: 1 из 3.');
   assert.ok(state.messages.value[1].includes('№ b'));
});

test('смена организации не продолжает групповую запись и не показывает чужой результат', async (t) => {
   const result = deferred();
   const post = t.mock.method(api, 'post', () => result.promise);
   const { auth, state } = mount(t, () => useStockCommands());
   const running = state.run(
      [draftDocument('a'), draftDocument('b')],
      'post',
      ''
   );
   auth.tenantId = 'organization-b';
   result.resolve({});
   assert.equal(await running, false);
   assert.equal(post.mock.callCount(), 1);
   assert.deepEqual(state.messages.value, []);
});

test('сортировка запрашивается у сервера и сбрасывает текущую страницу', async (t) => {
   const get = t.mock.method(api, 'get', async () => ({
      data: { items: [{ id: 'a' }], total: 60 },
   }));
   const { state } = mount(t, () =>
      useStockQuery(() => ({ resource: 'documents', params: {} }))
   );
   await tick();
   state.next();
   await tick();
   assert.equal(state.page.value, 2);
   state.sort('name');
   await tick();
   const params = get.mock.calls.at(-1).arguments[1].params;
   assert.equal(params.offset, 0);
   assert.equal(params.sort_by, 'name');
   assert.equal(params.order, 'asc');
   state.sort('name');
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.order, 'desc');
});

test('отмена черновика требует причину, передаёт версию и блокирует повторную отправку', async (t) => {
   const pending = deferred();
   const post = t.mock.method(api, 'post', () => pending.promise);
   const { state } = mount(t, () => useStockCommands());
   assert.equal(await state.run([draftDocument()], 'cancel', '  '), false);
   assert.equal(
      await state.run(
         [{ ...draftDocument(), status: 'posted' }],
         'cancel',
         'Причина'
      ),
      false
   );
   const running = state.run(
      [draftDocument()],
      'cancel',
      '  Ошибка в черновике  '
   );
   assert.equal(
      await state.run([draftDocument()], 'cancel', 'Ошибка в черновике'),
      false
   );
   assert.equal(post.mock.callCount(), 1);
   assert.equal(
      post.mock.calls[0].arguments[0],
      '/warehouse/documents/a/cancel'
   );
   assert.deepEqual(post.mock.calls[0].arguments[1], {
      expected_version: 3,
      reason: 'Ошибка в черновике',
   });
   assert.equal(
      post.mock.calls[0].arguments[2].headers['X-Tenant-ID'],
      'organization-a'
   );
   pending.resolve({});
   assert.equal(await running, true);
   assert.equal(state.succeeded.value, true);
});
test('сторно документа сторно и причина длиннее серверного ограничения не отправляются', async (t) => {
   const post = t.mock.method(api, 'post', async () => ({}));
   const { state } = mount(t, () => useStockCommands());
   await state.run(
      [{ ...draftDocument(), kind: 'reversal', status: 'posted' }],
      'reverse',
      'Причина'
   );
   await state.run([draftDocument()], 'cancel', 'x'.repeat(4001));
   assert.equal(post.mock.callCount(), 0);
});
const { useStockHistory } =
   await import('../src/modules/warehouse/composables/useStockHistory.ts');
const historyId = '20112233-4455-6677-8899-aabbccddeeff';
test('история загружается с организацией, дополнительной строкой и серверными страницами', async (t) => {
   const get = t.mock.method(api, 'get', async (_path, config) => ({
      data: Array.from(
         { length: config.params.offset === 0 ? config.params.limit : 1 },
         (_, index) => ({
            action: 'document.updated',
            actor_id: 'user',
            created_at: String(config.params.offset + index),
            details: { version: index },
         })
      ),
   }));
   const { state } = mount(t, () =>
      useStockHistory(
         () => historyId,
         () => 3
      )
   );
   await tick();
   assert.equal(
      get.mock.calls[0].arguments[0],
      `/warehouse/documents/${historyId}/history`
   );
   assert.equal(
      get.mock.calls[0].arguments[1].headers['X-Tenant-ID'],
      'organization-a'
   );
   assert.equal(get.mock.calls[0].arguments[1].params.limit, 11);
   assert.equal(state.items.value.length, 10);
   assert.equal(state.hasMore.value, true);
   state.next();
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 10);
   assert.equal(state.page.value, 2);
   assert.equal(state.items.value[0].created_at, '10');
   assert.equal(state.hasMore.value, false);
   state.setPageSize(5);
   await tick();
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 0);
   assert.equal(get.mock.calls.at(-1).arguments[1].params.limit, 6);
});
test('история другой организации очищается сразу, поздний ответ игнорируется', async (t) => {
   const pending = deferred();
   let calls = 0;
   const get = t.mock.method(api, 'get', () =>
      ++calls === 1 ? pending.promise : Promise.resolve({ data: [] })
   );
   const { auth, state } = mount(t, () =>
      useStockHistory(
         () => historyId,
         () => 1
      )
   );
   auth.tenantId = 'organization-b';
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   assert.deepEqual(state.items.value, []);
   pending.resolve({ data: [{ action: 'foreign' }] });
   await tick();
   assert.deepEqual(state.items.value, []);
});

test('новая версия документа обновляет историю с первой страницы', async (t) => {
   const version = ref(1);
   const get = t.mock.method(api, 'get', async () => ({
      data: Array.from({ length: 11 }, (_, i) => ({
         action: 'document.updated',
         created_at: String(i),
         actor_id: 'user',
         details: {},
      })),
   }));
   const { state } = mount(t, () =>
      useStockHistory(
         () => historyId,
         () => version.value
      )
   );
   await tick();
   state.next();
   await tick();
   version.value = 2;
   await tick();
   assert.equal(state.page.value, 1);
   assert.equal(get.mock.calls.at(-1).arguments[1].params.offset, 0);
});
test('ошибка обновления истории сохраняет ранее полученные события', async (t) => {
   let calls = 0;
   t.mock.method(api, 'get', async () => {
      if (++calls > 1) throw new Error('Нет соединения');
      return {
         data: [
            {
               action: 'document.created',
               created_at: 'date',
               actor_id: 'user',
               details: {},
            },
         ],
      };
   });
   const { state } = mount(t, () =>
      useStockHistory(
         () => historyId,
         () => 1
      )
   );
   await tick();
   await state.load();
   assert.equal(state.items.value[0].action, 'document.created');
   assert.ok(state.error.value);
   assert.equal(state.loading.value, false);
});

test('конфликт команды не отмечается успешным и сохраняет описание ошибки', async (t) => {
   t.mock.method(api, 'post', async () => {
      throw new Error('Конфликт версии');
   });
   const { state } = mount(t, () => useStockCommands());
   await state.run([draftDocument()], 'post', '');
   assert.equal(state.succeeded.value, false);
   assert.ok(
      state.messages.value.some((message) =>
         message.includes('Проверьте актуальное состояние')
      )
   );
});
