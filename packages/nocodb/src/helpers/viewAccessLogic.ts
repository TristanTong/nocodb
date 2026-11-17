import { extractRolesObj, ProjectRoles } from 'nocodb-sdk';

/** Roles that UI ACL columns apply to (editor / commenter / viewer). */
const UI_ACL_ROLES = new Set<string>([
  ProjectRoles.EDITOR,
  ProjectRoles.COMMENTER,
  ProjectRoles.VIEWER,
]);

export type DisabledVisibilityRow = {
  fk_view_id?: string;
  role?: string;
  disabled?: boolean | number | string;
};

/**
 * Pure: which views are visible for the given base_roles object.
 * No ModelRoleVisibility row ⇒ visible (matches UI ACL defaults).
 */
export function filterAccessibleViewIds(
  viewIds: string[],
  disabledList: DisabledVisibilityRow[],
  rolesObj: Record<string, boolean>,
): string[] {
  const userRoles = Object.keys(rolesObj || {}).filter(
    (r) => rolesObj[r] && UI_ACL_ROLES.has(r),
  );
  // If user has no editor/commenter/viewer bit but is somehow enforced,
  // treat as no ACL-role ⇒ no accessible views (fail closed).
  if (!userRoles.length) return [];

  const disabledByView = new Map<string, Map<string, boolean>>();
  for (const d of disabledList || []) {
    if (!d?.fk_view_id || !d?.role) continue;
    if (!disabledByView.has(d.fk_view_id)) {
      disabledByView.set(d.fk_view_id, new Map());
    }
    disabledByView.get(d.fk_view_id)!.set(d.role, !!d.disabled);
  }

  return viewIds.filter((vid) =>
    userRoles.some((role) => !disabledByView.get(vid)?.get(role)),
  );
}

export function shouldEnforceViewAccess(user?: {
  base_roles?: Record<string, boolean> | string;
  roles?: any;
}): boolean {
  if (!user) return false;
  // Service users are detected by caller (needs isServiceUser); here only role bits.
  const rolesObj = extractRolesObj(user.base_roles) || {};
  if (rolesObj[ProjectRoles.OWNER] || rolesObj[ProjectRoles.CREATOR]) {
    return false;
  }
  return true;
}
