/**
 * ponytail: assert-based self-check (no DB).
 * Run from repo root:
 *   node --import tsx packages/nocodb/src/helpers/viewAccessLogic.selfcheck.ts
 * or:
 *   cd packages/nocodb && npx tsx src/helpers/viewAccessLogic.selfcheck.ts
 */
import {
  filterAccessibleViewIds,
  shouldEnforceViewAccess,
} from './viewAccessLogic';

function assert(cond: any, msg: string) {
  if (!cond) throw new Error('FAIL: ' + msg);
}

{
  const ids = filterAccessibleViewIds(
    ['v1', 'v2'],
    [{ fk_view_id: 'v1', role: 'viewer', disabled: true }],
    { viewer: true },
  );
  assert(ids.length === 1 && ids[0] === 'v2', 'viewer sees only non-disabled');
}

{
  const ids = filterAccessibleViewIds(['v1', 'v2'], [], { viewer: true });
  assert(ids.length === 2, 'default visible');
}

{
  const ids = filterAccessibleViewIds(
    ['v1'],
    [{ fk_view_id: 'v1', role: 'viewer', disabled: true }],
    { viewer: true },
  );
  assert(ids.length === 0, 'all disabled');
}

{
  const ids = filterAccessibleViewIds(
    ['v1'],
    [{ fk_view_id: 'v1', role: 'viewer', disabled: true }],
    { editor: true, viewer: true },
  );
  assert(ids.length === 1, 'editor role keeps access');
}

assert(shouldEnforceViewAccess({ base_roles: { viewer: true } }) === true, 'enforce viewer');
assert(shouldEnforceViewAccess({ base_roles: { owner: true } }) === false, 'skip owner');
assert(shouldEnforceViewAccess({ base_roles: { creator: true } }) === false, 'skip creator');
assert(shouldEnforceViewAccess(undefined) === false, 'skip no user');

console.log('viewAccessLogic.selfcheck OK');
