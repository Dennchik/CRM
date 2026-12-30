import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createRenderer, nextTick, ref } from 'vue';
import { createPinia, setActivePinia } from 'pinia';

// Те же исходники выполняются без браузера; псевдоним проекта разрешается в файлы TypeScript.
registerHooks({
   resolve(specifier, context, nextResolve) {
      if (specifier.startsWith('@/')) {
         return nextResolve(new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href, context);
      }
      return nextResolve(specifier, context);
   },
});

const storage = new Map();
globalThis.localStorage = {
   getItem: key => storage.get(key) ?? null,
   setItem: (key, value) => storage.set(key, value),
   removeItem: key => storage.delete(key),
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useStockDraft } = await import('../src/modules/warehouse/composables/useStockDraft.ts');
const warehouseId = '00112233-4455-6677-8899-aabbccddeeff';
const productId = '10112233-4455-6677-8899-aabbccddeeff';
const documentId = '20112233-4455-6677-8899-aabbccddeeff';

const renderer = createRenderer({
   patchProp() {}, insert() {}, remove() {}, setElementText() {}, setText() {},
   createElement: () => ({}), createText: () => ({}), createComment: () => ({}),
   parentNode: () => null, nextSibling: () => null,
});
const tick = async () => { await new Promise(resolve => setImmediate(resolve)); await nextTick(); };
function deferred() {
   let resolve;
   const promise = new Promise(done => { resolve = done; });
   return { promise, resolve };
}
function document(overrides = {}) {
   return {
      id: documentId, number: '1', kind: 'receipt', status: 'draft', version: 3,
      warehouse_id: warehouseId, target_warehouse_id: null, document_at: '2026-12-29T10:00:00Z',
      comment: 'Исходный', lines: [{ id: 'line', product_id: productId, quantity: '1.000000', snapshot: { name: 'Товар', unit: 'м' } }],
      ...overrides,
   };
}
function mount(t, id = '', initialKind = () => 'receipt', source = () => null) {
   storage.clear();
   const pinia = createPinia();
   setActivePinia(pinia);
   const auth = useAuthStore();
   auth.tenantId = 'organization-a';
   const selectedId = ref(id);
   let state;
   const app = renderer.createApp({ setup() { state = useStockDraft(() => selectedId.value, initialKind, source); return () => null; } });
   app.use(pinia);
   app.mount({});
   t.after(() => app.unmount());
   return { auth, selectedId, state, app };
}
function fill(state) {
   state.draft.value.warehouse_id = warehouseId;
   state.draft.value.lines[0].product_id = productId;
   state.draft.value.lines[0].quantity = '2,5';
}

test('двойное нажатие создаёт один запрос и передаёт зафиксированную организацию', async t => {
   const response = deferred();
   const post = t.mock.method(api, 'post', () => response.promise);
   const { state } = mount(t);
   fill(state);
   const first = state.save();
   assert.equal(await state.save(), null);
   assert.equal(post.mock.callCount(), 1);
   assert.equal(post.mock.calls[0].arguments[2].headers['X-Tenant-ID'], 'organization-a');
   response.resolve({ data: document() });
   assert.equal((await first).id, documentId);
   assert.equal(state.dirty.value, false);
   assert.equal(state.saving.value, false);
});

test('поздний ответ прежней организации не заполняет форму новой', async t => {
   const first = deferred(), second = deferred();
   let count = 0;
   const get = t.mock.method(api, 'get', () => ++count === 1 ? first.promise : second.promise);
   const { auth, state } = mount(t, documentId);
   auth.tenantId = 'organization-b';
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   assert.equal(state.document.value, null);
   first.resolve({ data: document({ comment: 'Чужой поздний ответ' }) });
   await tick();
   assert.equal(state.document.value, null);
   second.resolve({ data: document({ comment: 'Новая организация' }) });
   await tick();
   assert.equal(state.draft.value.comment, 'Новая организация');
   assert.equal(get.mock.calls[1].arguments[1].headers['X-Tenant-ID'], 'organization-b');
});

test('сохранение прежней организации не переносит результат после переключения', async t => {
   const response = deferred();
   const post = t.mock.method(api, 'post', () => response.promise);
   const { auth, state } = mount(t);
   fill(state);
   const pending = state.save();
   auth.tenantId = 'organization-b';
   assert.equal(post.mock.calls[0].arguments[2].signal.aborted, true);
   response.resolve({ data: document() });
   assert.equal(await pending, null);
   assert.equal(state.document.value, null);
   assert.equal(state.draft.value.warehouse_id, '');
});

test('конфликт версии сохраняет правки и запрещает автоматическую повторную запись', async t => {
   t.mock.method(api, 'get', async () => ({ data: document() }));
   const put = t.mock.method(api, 'put', async () => { throw { isAxiosError: true, response: { status: 409, data: { error: { code: 'stock_version_conflict', message: 'Версия изменилась' } } } }; });
   const { state } = mount(t, documentId);
   await tick();
   state.draft.value.comment = 'Мои правки';
   assert.equal(await state.save(), null);
   assert.equal(put.mock.calls[0].arguments[1].expected_version, 3);
   assert.equal(state.draft.value.comment, 'Мои правки');
   assert.equal(state.conflict.value, true);
   assert.equal(state.dirty.value, true);
   assert.equal(await state.save(), null);
   assert.equal(put.mock.callCount(), 1);
});

test('обрыв связи при создании не приводит к автоматическому дубликату', async t => {
   const post = t.mock.method(api, 'post', async () => { throw new Error('Connection lost'); });
   const { state } = mount(t);
   fill(state);
   assert.equal(await state.save(), null);
   assert.equal(state.uncertain.value, true);
   assert.equal(state.dirty.value, true);
   assert.equal(await state.save(), null);
   assert.equal(post.mock.callCount(), 1);
});

test('проведённый документ доступен только для просмотра', async t => {
   t.mock.method(api, 'get', async () => ({ data: document({ status: 'posted' }) }));
   const put = t.mock.method(api, 'put', async () => { throw new Error('Недопустимый запрос'); });
   const { state } = mount(t, documentId);
   await tick();
   assert.equal(state.readonly.value, true);
   assert.equal(await state.save(), null);
   assert.equal(put.mock.callCount(), 0);
});

test('ошибки строк не отправляются на сервер, незавершённое чтение отменяется при уходе', async t => {
   const post = t.mock.method(api, 'post', async () => { throw new Error('Недопустимый запрос'); });
   const { state, selectedId, app } = mount(t);
   assert.equal(await state.save(), null);
   assert.ok(state.errors.value.length);
   assert.equal(post.mock.callCount(), 0);
   const response = deferred();
   const get = t.mock.method(api, 'get', () => response.promise);
   selectedId.value = documentId;
   assert.equal(get.mock.callCount(), 1);
   app.unmount();
   assert.equal(get.mock.calls[0].arguments[1].signal.aborted, true);
   response.resolve({ data: document() });
   await tick();
   assert.equal(state.document.value, null);
});


test('новый документ получает вид из раздела без ложного признака несохранённых правок', async t => {
   const kind = ref('adjustment');
   const { state, auth } = mount(t, '', () => kind.value);
   assert.equal(state.draft.value.kind, 'adjustment');
   assert.equal(state.dirty.value, false);
   kind.value = 'transfer';
   await tick();
   assert.equal(state.draft.value.kind, 'transfer');
   assert.equal(state.dirty.value, false);
   auth.tenantId = 'organization-b';
   assert.equal(state.draft.value.kind, 'transfer');
   assert.equal(state.dirty.value, false);
});

test('вид раздела не заменяет вид уже существующего документа', async t => {
   t.mock.method(api, 'get', async () => ({ data: document({ kind: 'issue' }) }));
   const { state } = mount(t, documentId, () => 'adjustment');
   await tick();
   assert.equal(state.draft.value.kind, 'issue');
   assert.equal(state.dirty.value, false);
});


test('создание из CRM отправляет документ и источник одним запросом', async t => {
   const source = { entity_type: 'company', entity_id: '30112233-4455-6677-8899-aabbccddeeff' };
   const post = t.mock.method(api, 'post', async () => ({ data: document() }));
   const { state } = mount(t, '', () => 'receipt', () => source);
   fill(state);
   await state.save();
   assert.equal(post.mock.callCount(), 1);
   assert.equal(post.mock.calls[0].arguments[0], '/warehouse/documents/from-crm');
   assert.deepEqual(post.mock.calls[0].arguments[1].source, source);
   assert.equal(post.mock.calls[0].arguments[2].headers['X-Tenant-ID'], 'organization-a');
});
test('неизвестный результат связанного создания блокирует повтор и не запускает отдельную запись связи', async t => {
   const post = t.mock.method(api, 'post', async () => { throw new Error('Соединение прервано'); });
   const { state } = mount(t, '', () => 'issue', () => ({ entity_type: 'deal', entity_id: documentId }));
   fill(state);
   await state.save();
   assert.equal(state.uncertain.value, true);
   await state.save();
   assert.equal(post.mock.callCount(), 1);
});
