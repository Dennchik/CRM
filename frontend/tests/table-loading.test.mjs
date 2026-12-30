import assert from 'node:assert/strict';
import test from 'node:test';
import { createRenderer, shallowRef } from 'vue';
import { useTableLoading } from '../src/components/useTableLoading.ts';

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
function mount(t) {
   t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 });
   const rows = shallowRef([{ id: 'old' }]);
   const busy = shallowRef(false);
   const scope = shallowRef('a');
   let state;
   const app = renderer.createApp({
      setup() {
         state = useTableLoading(
            () => rows.value,
            () => busy.value,
            () => scope.value
         );
         return () => null;
      },
   });
   app.mount({});
   t.after(() => app.unmount());
   return { rows, busy, scope, state };
}
test('быстрый ответ ожидает 300 мс прелоадера, затем начинается проявление на 250 мс', (t) => {
   const { rows, busy, state } = mount(t);
   busy.value = true;
   t.mock.timers.tick(50);
   rows.value = [{ id: 'new' }];
   busy.value = false;
   t.mock.timers.tick(249);
   assert.equal(state.pending.value, true);
   assert.equal(state.displayedRows.value[0].id, 'old');
   t.mock.timers.tick(1);
   assert.equal(state.pending.value, false);
   assert.equal(state.displayedRows.value[0].id, 'new');
   assert.equal(state.revealing.value, true);
   t.mock.timers.tick(249);
   assert.equal(state.revealing.value, true);
   t.mock.timers.tick(1);
   assert.equal(state.revealing.value, false);
});
test('медленный запрос не получает дополнительную задержку 300 мс', (t) => {
   const { rows, busy, state } = mount(t);
   busy.value = true;
   t.mock.timers.tick(700);
   rows.value = [{ id: 'new' }];
   busy.value = false;
   t.mock.timers.tick(0);
   assert.equal(state.pending.value, false);
   assert.equal(state.displayedRows.value[0].id, 'new');
});
test('смена организации сразу убирает старые строки и отменяет отложенный показ', (t) => {
   const { rows, busy, scope, state } = mount(t);
   busy.value = true;
   rows.value = [{ id: 'old-response' }];
   busy.value = false;
   scope.value = 'b';
   assert.deepEqual(state.displayedRows.value, []);
   rows.value = [];
   busy.value = true;
   assert.deepEqual(state.displayedRows.value, []);
   t.mock.timers.tick(400);
   assert.deepEqual(state.displayedRows.value, []);
   assert.equal(state.pending.value, true);
});
test('повторный запрос отменяет завершение предыдущего прелоадера', (t) => {
   const { rows, busy, state } = mount(t);
   busy.value = true;
   rows.value = [{ id: 'first' }];
   busy.value = false;
   t.mock.timers.tick(100);
   busy.value = true;
   t.mock.timers.tick(300);
   assert.equal(state.pending.value, true);
   assert.equal(state.displayedRows.value[0].id, 'old');
   rows.value = [{ id: 'latest' }];
   busy.value = false;
   t.mock.timers.tick(0);
   assert.equal(state.displayedRows.value[0].id, 'latest');
});
