import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import { createPinia, setActivePinia, disposePinia } from 'pinia';
import { effectScope, shallowRef, nextTick } from 'vue';

registerHooks({
   resolve(specifier, context, next) {
      const path = specifier.startsWith('@/')
         ? new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href
         : specifier === './useTaskActivityAutomation'
           ? './useTaskActivityAutomation.ts'
           : specifier;
      return next(path, context);
   },
});
globalThis.localStorage = {
   getItem: () => null,
   setItem() {},
   removeItem() {},
};
const { api } = await import('../src/core/api.ts');
const { useAuthStore } = await import('../src/stores/auth.ts');
const { useAutomationDesigner } =
   await import('../src/modules/platform/composables/useAutomationDesigner.ts');
const { defaultProcess } =
   await import('../src/modules/platform/automationDesigner.ts');
const tick = () => new Promise((resolve) => setImmediate(resolve));
const config = (version = 1) => ({
   available: true,
   enabled: false,
   version: 'generation',
   designer: {
      draft_version: version,
      draft: { ...defaultProcess(), name: `Черновик ${version}` },
      published: null,
      published_revision: null,
   },
});
function setup(t, role = 'owner', profile) {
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
   t.mock.method(api, 'get', async () => ({ data: { items: [], total: 0 } }));
   const setting = shallowRef(
         profile
            ? {
                 ...config(),
                 designer: {
                    ...config().designer,
                    draft: profile.definition(),
                 },
              }
            : config()
      ),
      scopeKey = shallowRef('user:a:owner'),
      updates = [];
   const scope = effectScope();
   const state = scope.run(() =>
      useAutomationDesigner(
         () => setting.value,
         () => scopeKey.value,
         (value) => {
            updates.push(value);
            setting.value = value;
         },
         profile
      )
   );
   t.after(() => {
      scope.stop();
      disposePinia(pinia);
   });
   return { auth, setting, scopeKey, updates, state };
}
test('фоновое обновление сохраняет изменённый текст и показывает конфликт', async (t) => {
   const { state, setting } = setup(t);
   assert.equal(state.draft.value.name, 'Черновик 1');
   state.draft.value.name = 'Мой текст';
   setting.value = config(2);
   await nextTick();
   assert.equal(state.draft.value.name, 'Мой текст');
   assert.equal(state.conflict.value, true);
   const request = t.mock.method(api, 'request', async () => ({
      data: config(3),
   }));
   assert.equal(await state.publish(), false);
   assert.equal(request.mock.callCount(), 0);
});
test('сохранение передаёт версию черновика и отдельную копию схемы', async (t) => {
   const { state, updates } = setup(t);
   state.draft.value.title_contains = 'Предложение';
   const request = t.mock.method(api, 'request', async () => ({
      data: config(2),
   }));
   assert.equal(await state.saveDraft(), true);
   const sent = request.mock.calls[0].arguments[0];
   assert.equal(sent.data.expected_draft_version, 1);
   assert.equal(sent.data.definition.title_contains, 'Предложение');
   assert.equal(sent.headers['X-Tenant-ID'], 'a');
   assert.equal(updates.length, 1);
   assert.equal(state.dirty.value, false);
});
test('публикация отправляет обе версии и не включает процесс', async (t) => {
   const { state, updates } = setup(t);
   const request = t.mock.method(api, 'request', async () => ({
      data: config(),
   }));
   assert.equal(await state.publish(), true);
   assert.deepEqual(request.mock.calls[0].arguments[0].data, {
      expected_draft_version: 1,
      expected_configuration_version: 'generation',
   });
   assert.equal(updates[0].enabled, false);
});
test('загрузка черновика получает свежие данные сервера', async (t) => {
   const { state } = setup(t);
   state.draft.value.name = 'Несохранённое';
   const request = t.mock.method(api, 'request', async () => ({
      data: config(4),
   }));
   await state.resetDraft();
   assert.equal(request.mock.calls[0].arguments[0].method, 'get');
   assert.equal(state.draftVersion.value, 4);
   assert.equal(state.dirty.value, false);
});
test('поздняя запись и старые свойства не попадают в другую организацию', async (t) => {
   const { state, auth, scopeKey, setting, updates } = setup(t);
   let finish;
   t.mock.method(
      api,
      'request',
      () =>
         new Promise((resolve) => {
            finish = resolve;
         })
   );
   const saving = state.saveDraft();
   auth.setTenant('b');
   await nextTick();
   assert.equal(state.draftVersion.value, 0);
   finish({ data: config(8) });
   await saving;
   assert.equal(updates.length, 0);
   assert.equal(state.draftVersion.value, 0);
   setting.value = config(9);
   await nextTick();
   assert.equal(state.draftVersion.value, 0);
   scopeKey.value = 'user:b:owner';
   await nextTick();
   assert.equal(state.draftVersion.value, 9);
});
test('проверка примера не сохраняет настройку', async (t) => {
   const { state, updates } = setup(t);
   const request = t.mock.method(api, 'request', async () => ({
      data: {
         conditions_match: true,
         would_create_activity: true,
         target_types: ['company'],
      },
   }));
   await state.preview('Задача', ['company']);
   assert.ok(request.mock.calls[0].arguments[0].url.endsWith('/preview'));
   assert.equal(updates.length, 0);
   assert.equal(state.previewResult.value.would_create_activity, true);
});
test('отзыв прав очищает схему и закрывает запись', async (t) => {
   const { state } = setup(t);
   await tick();
   t.mock.method(api, 'get', async () => {
      throw { isAxiosError: true, response: { status: 403 } };
   });
   const request = t.mock.method(api, 'request', async () => ({
      data: config(2),
   }));
   await state.loadVersions();
   assert.equal(state.denied.value, true);
   assert.equal(state.draft.value.name, defaultProcess().name);
   assert.equal(await state.saveDraft(), false);
   assert.equal(request.mock.callCount(), 0);
});

const { processConditions, conditionStats, conditionProblem } =
   await import('../src/modules/platform/automationConditions.ts');
const { cloneProcess } =
   await import('../src/modules/platform/automationDesigner.ts');
const nested = () => ({
   kind: 'group',
   operator: 'or',
   items: [
      { kind: 'title_contains', value: 'Предложение' },
      {
         kind: 'group',
         operator: 'and',
         items: [{ kind: 'has_link', value: 'company' }],
      },
   ],
});

test('прежние условия отображаются как И без изменения сохранённой схемы', () => {
   const definition = {
      ...defaultProcess(),
      title_contains: 'x',
      required_link: 'company',
   };
   assert.deepEqual(processConditions(definition), {
      kind: 'group',
      operator: 'and',
      items: [
         { kind: 'title_contains', value: 'x' },
         { kind: 'has_link', value: 'company' },
      ],
   });
   assert.equal(definition.schema_version, 1);
   assert.equal(definition.conditions, undefined);
   assert.equal(processConditions(defaultProcess()), null);
});
test('копия публикации не разделяет вложенные группы и массивы с черновиком', () => {
   const definition = {
      ...defaultProcess(),
      schema_version: 2,
      conditions: nested(),
   };
   const copy = cloneProcess(definition);
   copy.conditions.items[1].items[0].value = 'deal';
   assert.equal(definition.conditions.items[1].items[0].value, 'company');
   assert.deepEqual(conditionStats(copy.conditions), {
      nodes: 4,
      leaves: 2,
      depth: 2,
   });
});
test('пустые группы и фрагменты требуют исправления до запроса', async (t) => {
   const { state } = setup(t);
   state.draft.value = {
      ...defaultProcess(),
      schema_version: 2,
      conditions: {
         kind: 'group',
         operator: 'and',
         items: [{ kind: 'title_contains', value: ' ' }],
      },
   };
   const request = t.mock.method(api, 'request', async () => ({
      data: config(2),
   }));
   assert.equal(await state.saveDraft(), false);
   await state.preview('Задача', ['company']);
   assert.equal(request.mock.callCount(), 0);
   assert.ok(conditionProblem({ kind: 'group', operator: 'or', items: [] }));
});
test('сохранение и проверка примера передают полное дерево версии 2', async (t) => {
   const { state } = setup(t);
   state.draft.value = {
      ...defaultProcess(),
      schema_version: 2,
      conditions: nested(),
   };
   const request = t.mock.method(api, 'request', async ({ url }) => ({
      data: url.endsWith('/draft')
         ? {
              ...config(2),
              designer: {
                 ...config(2).designer,
                 draft: cloneProcess(state.draft.value),
              },
           }
         : {
              conditions_match: true,
              would_create_activity: true,
              target_types: ['company'],
           },
   }));
   assert.equal(await state.saveDraft(), true);
   await state.preview('Предложение', ['company']);
   for (const call of request.mock.calls) {
      assert.equal(call.arguments[0].data.definition.schema_version, 2);
      assert.deepEqual(call.arguments[0].data.definition.conditions, nested());
   }
});
test('изменение вложенного условия отмечает черновик и очищает прошлую проверку', async (t) => {
   const { state } = setup(t);
   state.copyVersion({
      ...defaultProcess(),
      schema_version: 2,
      conditions: nested(),
   });
   t.mock.method(api, 'request', async () => ({
      data: {
         conditions_match: true,
         would_create_activity: true,
         target_types: ['company'],
      },
   }));
   await state.preview('Предложение', ['company']);
   state.draft.value.conditions.items[1].items[0].value = 'deal';
   await nextTick();
   assert.equal(state.dirty.value, true);
   assert.equal(state.previewResult.value, null);
});

const { WAREHOUSE_AUTOMATION } =
   await import('../src/modules/platform/automationDesigner.ts');
test('складской конструктор использует собственные схему и адреса', async (t) => {
   const { state, setting } = setup(t, 'owner', WAREHOUSE_AUTOMATION);
   assert.equal(state.draft.value.trigger, 'warehouse.document.changed');
   assert.deepEqual(state.draft.value.targets, ['company', 'deal']);
   const request = t.mock.method(api, 'request', async () => ({
      data: setting.value,
   }));
   await state.saveDraft();
   assert.ok(
      request.mock.calls[0].arguments[0].url.endsWith(
         '/warehouse-document-activity/draft'
      )
   );
   assert.equal(
      request.mock.calls[0].arguments[0].data.definition.action,
      'crm.record_warehouse_document_activity'
   );
   assert.deepEqual(
      WAREHOUSE_AUTOMATION.links.map((item) => item.value),
      ['company', 'deal']
   );
});

test('объяснение примера сохраняется и очищается после изменения вложенного условия', async (t) => {
   const { state } = setup(t);
   const explanation = {
      kind: 'group',
      matched: false,
      operator: 'and',
      value: null,
      items: [
         {
            kind: 'has_link',
            matched: false,
            operator: null,
            value: 'deal',
            items: [],
         },
      ],
   };
   t.mock.method(api, 'request', async () => ({
      data: {
         conditions_match: false,
         would_create_activity: false,
         target_types: [],
         explanation,
      },
   }));
   await state.preview('Задача', ['company']);
   assert.deepEqual(state.previewResult.value.explanation, explanation);
   state.draft.value.name = 'Изменено';
   await nextTick();
   assert.equal(state.previewResult.value, null);
});

test('независимые правила сохраняются по разным адресам без смешивания черновиков', async (t) => {
   const { TASK_AUTOMATION } =
      await import('../src/modules/platform/automationDesigner.ts');
   const first = setup(t, 'owner', {
      ...TASK_AUTOMATION,
      path: TASK_AUTOMATION.path + '/rules/first',
   });
   const second = setup(t, 'owner', {
      ...TASK_AUTOMATION,
      path: TASK_AUTOMATION.path + '/rules/second',
   });
   first.state.draft.value.name = 'Первое';
   second.state.draft.value.name = 'Второе';
   const request = t.mock.method(api, 'request', async ({ url }) => ({
      data: {
         ...config(2),
         designer: {
            ...config(2).designer,
            draft: {
               ...defaultProcess(),
               name: url.includes('/first/') ? 'Первое' : 'Второе',
            },
         },
      },
   }));
   await first.state.saveDraft();
   await second.state.saveDraft();
   assert.ok(
      request.mock.calls[0].arguments[0].url.endsWith('/rules/first/draft')
   );
   assert.ok(
      request.mock.calls[1].arguments[0].url.endsWith('/rules/second/draft')
   );
   assert.equal(first.state.draft.value.name, 'Первое');
   assert.equal(second.state.draft.value.name, 'Второе');
});
