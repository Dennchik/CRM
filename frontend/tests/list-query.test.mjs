import assert from 'node:assert/strict';
import test from 'node:test';
import { createRenderer, nextTick, ref } from 'vue';
import { createMemoryHistory, createRouter } from 'vue-router';
import { useListQuery } from '../src/core/useListQuery.ts';

test('фильтры и номер страницы восстанавливаются из URL и записываются обратно', async () => {
   const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', component: { render: () => null } }],
   });
   await router.push('/?search=alpha&page=3');
   await router.isReady();
   const offset = ref(0);
   const search = ref('');
   let calls = 0;
   let sync;
   const renderer = createRenderer({
      patchProp() {}, insert() {}, remove() {}, setElementText() {}, setText() {},
      createElement: () => ({}), createText: () => ({}), createComment: () => ({}),
      parentNode: () => null, nextSibling: () => null,
   });
   const app = renderer.createApp({
      setup() {
         ({ sync } = useListQuery(offset, 20, () => ({ search: search.value }), (query) => {
            search.value = query.search ?? '';
         }, async () => { calls++; }));
         return () => null;
      },
   });
   app.use(router);
   app.mount({});
   assert.equal(search.value, 'alpha');
   assert.equal(offset.value, 40);
   search.value = 'beta';
   offset.value = 20;
   sync();
   await new Promise((resolve) => setImmediate(resolve));
   await nextTick();
   assert.equal(router.currentRoute.value.query.search, 'beta');
   assert.equal(router.currentRoute.value.query.page, '2');
   await router.push('/?search=gamma');
   await nextTick();
   assert.equal(search.value, 'gamma');
   assert.equal(offset.value, 0);
   assert.ok(calls >= 3);
   app.unmount();
});
