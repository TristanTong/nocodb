import { extractRolesObj, isServiceUser } from 'nocodb-sdk';
import type { NcContext } from '~/interface/config';
import { ModelRoleVisibility, View } from '~/models';
import { NcError } from '~/helpers/catchError';
import {
  filterAccessibleViewIds,
  shouldEnforceViewAccess as shouldEnforceByRole,
} from '~/helpers/viewAccessLogic';

export {
  filterAccessibleViewIds,
  shouldEnforceViewAccess as shouldEnforceViewAccessByRole,
} from '~/helpers/viewAccessLogic';

export function shouldEnforceViewAccess(user?: any): boolean {
  if (!user) return false;
  if (isServiceUser(user)) return false;
  return shouldEnforceByRole(user);
}

/**
 * Enforce ModelRoleVisibility on Data API model/view resolution.
 * Owner/Creator/service/no-user: passthrough.
 * Else: forbid empty access; auto-bind single accessible view; require viewId if many.
 */
export async function enforceDataViewAccess(
  context: NcContext,
  param: {
    modelId: string;
    baseId: string;
    view?: View | null;
    viewId?: string;
    user?: any;
    /** Row move etc.: table must be reachable, but viewId is optional. */
    viewOptional?: boolean;
  },
): Promise<View | null> {
  const existing = param.view ?? null;
  const requestedId = param.viewId || existing?.id;

  if (!shouldEnforceViewAccess(param.user)) {
    return existing;
  }

  const rolesObj = extractRolesObj(param.user?.base_roles) || {};
  const views = await View.list(context, param.modelId);
  const disabledList = await ModelRoleVisibility.list(
    context,
    param.baseId || context.base_id,
  );

  const accessibleIds = new Set(
    filterAccessibleViewIds(
      views.map((v) => v.id),
      disabledList,
      rolesObj,
    ),
  );
  const accessible = views.filter((v) => accessibleIds.has(v.id));

  if (!accessible.length) {
    NcError.get(context).forbidden(
      'No accessible view for this table under current role',
    );
  }

  if (requestedId) {
    const hit = accessible.find((v) => v.id === requestedId);
    if (!hit) {
      NcError.get(context).forbidden('View is not accessible for this role');
    }
    return hit;
  }

  if (param.viewOptional) {
    return null;
  }

  if (accessible.length === 1) {
    return accessible[0];
  }

  NcError.get(context).badRequest(
    'viewId is required: multiple views are accessible for this role',
  );
}
