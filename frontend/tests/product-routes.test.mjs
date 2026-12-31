import assert from 'node:assert/strict';
import test from 'node:test';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
   navigationTargets,
   productRoutePolicies,
   relationshipRouteNames,
   relationshipRouteTarget,
} from '../src/modules/platform/productRoutes.ts';

const backend = fileURLToPath(new URL('../../backend/', import.meta.url));
const python = fileURLToPath(
   new URL('../../backend/.venv/Scripts/python.exe', import.meta.url)
);
const contract = JSON.parse(
   execFileSync(
      python,
      [
         '-X',
         'utf8',
         '-c',
         `
import json
from dataclasses import asdict
from app.platform_core.product_registry.manifests import CRM_MANIFEST,TASKS_MANIFEST,WAREHOUSE_MANIFEST
from app.bootstrap.product_registry import register_builtin_products
from app.platform_core.product_registry.registry import list_product_provider_keys
register_builtin_products()
print(json.dumps({ "manifests": [{ 'product': m.product_code, 'items': [asdict(n) for n in m.navigation] }
                 for m in (CRM_MANIFEST,TASKS_MANIFEST,WAREHOUSE_MANIFEST)], "providers": list_product_provider_keys() }, ensure_ascii=False))
`,
      ],
      { cwd: backend, encoding: 'utf8' }
   )
);
const manifests = contract.manifests;
const router = readFileSync(
   new URL('../src/router/index.ts', import.meta.url),
   'utf8'
);
const routes = [
   ...router.matchAll(/path:\s*'([^']*)'[\s\S]*?name:\s*'([^']+)'/g),
].map(([, path, name]) => ({ path: '/' + path, name }));

test('каждый пункт настоящего серверного манифеста имеет разрешённый ключ и существующий маршрут', () => {
   const codes = [];
   for (const manifest of manifests)
      for (const item of manifest.items) {
         codes.push(item.item_code);
         const target = navigationTargets[item.item_code];
         assert.ok(target, item.item_code);
         assert.equal(target.path, item.route);
         const route = routes.find((route) => route.name === target.name);
         assert.ok(route, target.name);
         assert.equal(item.route.split('?')[0], route.path);
         assert.deepEqual(productRoutePolicies[target.name], {
            product: manifest.product,
            permission: item.permission,
         });
      }
   assert.deepEqual(Object.keys(navigationTargets).sort(), codes.sort());
});

test('все существующие страницы продуктов, включая формы и шаблоны, имеют общую защиту', () => {
   for (const route of routes) {
      if (
         !/^\/(companies|contacts|leads|deals|pipelines|activities|tasks|warehouse)(\/|$)/.test(
            route.path
         )
      )
         continue;
      if (route.name === 'warehouse-unavailable') continue;
      assert.ok(productRoutePolicies[route.name], route.name);
   }
   for (const name of Object.keys(productRoutePolicies))
      assert.ok(
         routes.some((route) => route.name === name),
         name
      );
});

test('ключи поставщиков связей имеют защищённый маршрут либо явно отсутствующую страницу', () => {
   const keys = contract.providers.map(
      ([product, entity]) => `${product}.${entity}.detail`
   );
   assert.deepEqual(Object.keys(relationshipRouteNames).sort(), keys.sort());
   for (const [product, entity] of contract.providers) {
      const target = relationshipRouteTarget({
         product_code: product,
         entity_type: entity,
         route_key: `${product}.${entity}.detail`,
         entity_id: 'accepted-id',
      });
      if (product === 'warehouse' && entity === 'reservation') {
         assert.equal(target, null);
         continue;
      }
      assert.ok(target);
      assert.ok(routes.some((route) => route.name === target.name));
      assert.equal(productRoutePolicies[target.name].product, product);
      assert.deepEqual(target.params, { id: 'accepted-id' });
   }
});

test('неизвестный и чужой ключ отношения не создаёт ссылку', () => {
   for (const key of [
      '__proto__',
      'constructor',
      'unknown.key',
      'warehouse.document.detail',
   ])
      assert.equal(
         relationshipRouteTarget({
            product_code: 'crm',
            entity_type: 'company',
            route_key: key,
            entity_id: 'id',
         }),
         null
      );
});
