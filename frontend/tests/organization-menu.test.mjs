import assert from 'node:assert/strict';
import test from 'node:test';

import { otherOrganizations } from '../src/modules/auth/types.ts';

const memberships = [
   { tenant_id: 'a', organization_name: 'Первая', role_code: 'owner', is_active: true },
   { tenant_id: 'b', organization_name: 'Вторая', role_code: 'member', is_active: true },
   { tenant_id: 'c', organization_name: 'Недоступная', role_code: 'member', is_active: false },
];

test('при одной активной организации список других организаций пуст', () => {
   assert.deepEqual(otherOrganizations([memberships[0], memberships[2]], 'a'), []);
});

test('показываются только другие активные организации', () => {
   assert.deepEqual(otherOrganizations(memberships, 'a'), [memberships[1]]);
   assert.deepEqual(otherOrganizations(memberships, 'b'), [memberships[0]]);
});

test('без выбранной или при неактивной организации переключение недоступно', () => {
   assert.deepEqual(otherOrganizations(memberships, null), []);
   assert.deepEqual(otherOrganizations(memberships, 'c'), []);
   assert.deepEqual(otherOrganizations(memberships, 'missing'), []);
});
