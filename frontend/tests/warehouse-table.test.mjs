import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createRenderer, h, nextTick } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import { parse, compileScript } from '@vue/compiler-sfc';
import ts from 'typescript';

// Компилируем реальные компоненты, чтобы проверить запасной вывод ячеек в шаблоне.
registerHooks({
   resolve(specifier, context, nextResolve) {
      if (
         specifier === './useTableLoading' ||
         specifier === './useTablePreferences'
      )
         return nextResolve(`${specifier}.ts`, context);
      if (specifier === './collapse')
         return nextResolve('./collapse.ts', context);
      if (specifier.startsWith('@/'))
         return nextResolve(
            new URL(
               `../src/${specifier.slice(2)}${/\.\w+$/.test(specifier) ? '' : '.ts'}`,
               import.meta.url
            ).href,
            context
         );
      return nextResolve(specifier, context);
   },
   load(url, context, nextLoad) {
      if (url.endsWith('/assets/collapse.ts'))
         return {
            format: 'module',
            source: 'export default class { show() {} hide() {} destroy() {} }',
            shortCircuit: true,
         };
      if (url.endsWith('/assets/select.ts'))
         return {
            format: 'module',
            source: ts.transpileModule(
               readFileSync(fileURLToPath(url), 'utf8'),
               {
                  compilerOptions: {
                     target: ts.ScriptTarget.ESNext,
                     module: ts.ModuleKind.ESNext,
                  },
               }
            ).outputText,
            shortCircuit: true,
         };
      if (url.endsWith('.scss'))
         return { format: 'module', source: 'export {};', shortCircuit: true };
      if (url.endsWith('.vue')) {
         const filename = fileURLToPath(url);
         const { descriptor } = parse(readFileSync(filename, 'utf8'), {
            filename,
         });
         const script = compileScript(descriptor, {
            id: filename,
            inlineTemplate: true,
         });
         return {
            format: 'module',
            source: ts.transpileModule(script.content, {
               compilerOptions: {
                  target: ts.ScriptTarget.ESNext,
                  module: ts.ModuleKind.ESNext,
               },
            }).outputText,
            shortCircuit: true,
         };
      }
      return nextLoad(url, context);
   },
});
const storage = new Map();
globalThis.localStorage = {
   getItem: (key) => storage.get(key) ?? null,
   setItem: (key, value) => storage.set(key, value),
   removeItem: (key) => storage.delete(key),
};
const { default: WarehouseTable } =
   await import('../src/modules/warehouse/components/WarehouseTable.vue');

for (const variant of [
   {
      title: 'общая таблица отображает обычные поля и пустое значение без отдельного слота',
   },
   {
      title: 'старые настройки столбцов без названия продолжают работать',
      preferences: [
         { key: 'name', visible: true, order: 0 },
         { key: 'unit', visible: false, order: 1 },
      ],
   },
   {
      title: 'личное название применяется к заголовку, а недоступное поле нельзя включить через хранилище',
      preferences: [
         { key: 'name', visible: true, order: 0, label: 'Площадка' },
         { key: 'price', visible: true, order: 1 },
      ],
   },
])
   test(variant.title, async (t) => {
      storage.clear();
      if (variant.preferences)
         storage.set(
            'crystal:data-table:warehouse:test:guest:no-tenant:v1',
            JSON.stringify(variant.preferences)
         );
      globalThis.document = { addEventListener() {}, removeEventListener() {} };
      globalThis.window = { addEventListener() {}, removeEventListener() {} };
      t.after(() => {
         delete globalThis.document;
         delete globalThis.window;
      });
      const portal = { children: [] };
      const parents = new WeakMap();
      function remove(node) {
         const parent = parents.get(node);
         if (parent) parent.children.splice(parent.children.indexOf(node), 1);
         parents.delete(node);
      }
      const renderer = createRenderer({
         querySelector: () => portal,
         patchProp() {},
         remove,
         setText(node, text) {
            node.text = text;
         },
         insert(node, parent, anchor) {
            remove(node);
            const index = anchor ? parent.children.indexOf(anchor) : -1;
            parent.children.splice(
               index < 0 ? parent.children.length : index,
               0,
               node
            );
            parents.set(node, parent);
         },
         setElementText(node, text) {
            node.text = text;
         },
         createElement: (tag) => ({
            tag,
            children: [],
            getBoundingClientRect: () => ({ height: 48 }),
         }),
         createText: (text) => ({ text, children: [] }),
         createComment: () => ({ children: [] }),
         parentNode: (node) => parents.get(node),
         nextSibling: (node) => {
            const parent = parents.get(node);
            return parent?.children[parent.children.indexOf(node) + 1] ?? null;
         },
      });
      const pinia = createPinia();
      setActivePinia(pinia);
      const app = renderer.createApp({
         render: () =>
            h(WarehouseTable, {
               rows: [{ id: '1', name: 'Склад А', unit: null }],
               columns: [
                  { key: 'name', label: 'Склад', sortable: true },
                  { key: 'unit', label: 'Единица' },
                  {
                     key: 'price',
                     label: 'Цена',
                     unavailableReason: 'Пока не учитывается',
                     defaultVisible: false,
                  },
               ],
               rowKey: (row) => row.id,
               tableKey: 'test',
               label: 'Проверка',
            }),
      });
      app.component('RouterLink', {
         render() {
            return this.$slots.default?.();
         },
      });
      app.use(pinia);
      const root = { children: [] };
      app.mount(root);
      await nextTick();
      const collect = (node) =>
         [node.text ?? '', ...(node.children ?? []).map(collect)].join(' ');
      const text = collect(root);
      assert.ok(text.includes('Склад А'));
      if (
         variant.preferences?.some(
            (preference) => preference.key === 'unit' && !preference.visible
         )
      )
         assert.ok(!text.includes('Единица'));
      else assert.ok(text.includes('—'));
      if (variant.preferences?.some((preference) => preference.label))
         assert.ok(text.includes('Площадка'));
      assert.ok(!text.includes('Цена'));
      app.unmount();
   });
