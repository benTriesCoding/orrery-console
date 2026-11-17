// The permission editor's rules (FR-USER-03, D-142/D-143), kept apart from the component so
// they can be tested on their own. The grid holds, per module, the actions ticked now. The
// browser keeps the server's rule that every other action needs view: ticking an action
// also ticks view, and unticking view unticks the rest. Only rows that differ from the
// role's defaults are sent; the server stores nothing for the others.
import type {
  ModulePermissions,
  PermissionAction,
  PermissionModule,
  PermissionsIn,
} from "../../api/types";

/** The grid's columns, in the server's order. */
export const ACTIONS: readonly PermissionAction[] = [
  "view",
  "create",
  "edit",
  "delete",
  "export",
  "reveal",
];

/** The actions ticked now, per module. */
export type Ticked = Partial<Record<PermissionModule, PermissionAction[]>>;

function ordered(actions: Iterable<PermissionAction>): PermissionAction[] {
  const set = new Set(actions);
  return ACTIONS.filter((action) => set.has(action));
}

export function sameActions(a: readonly PermissionAction[], b: readonly PermissionAction[]) {
  const left = ordered(a);
  const right = ordered(b);
  return left.length === right.length && left.every((action, index) => action === right[index]);
}

/** The grid as the server sent it. */
export function tickedFrom(rows: readonly ModulePermissions[]): Ticked {
  return Object.fromEntries(rows.map((row) => [row.module, ordered(row.actions)]));
}

/** The row's actions after (un)ticking one of them, keeping "view before anything else". */
export function toggle(
  row: ModulePermissions,
  current: readonly PermissionAction[],
  action: PermissionAction,
  checked: boolean,
): PermissionAction[] {
  const hasView = row.available.includes("view");
  if (!checked) {
    return action === "view" ? [] : current.filter((item) => item !== action);
  }
  return ordered([...current, action, ...(hasView ? (["view"] as const) : [])]);
}

/** True when the row's ticks differ from the role's defaults (shown as Custom). */
export function isCustom(row: ModulePermissions, ticked: Ticked): boolean {
  return !sameActions(ticked[row.module] ?? [], row.defaults);
}

/** True when anything differs from what the server sent. */
export function hasChanges(rows: readonly ModulePermissions[], ticked: Ticked): boolean {
  return rows.some((row) => !sameActions(ticked[row.module] ?? [], row.actions));
}

/** The grid with every row back to the role's defaults. */
export function defaultsOf(rows: readonly ModulePermissions[]): Ticked {
  return Object.fromEntries(rows.map((row) => [row.module, ordered(row.defaults)]));
}

/** The body of PUT /accounts/{id}/permissions: the rows that differ from the role's. */
export function toPermissionsIn(rows: readonly ModulePermissions[], ticked: Ticked): PermissionsIn {
  return {
    modules: rows
      .filter((row) => isCustom(row, ticked))
      .map((row) => ({ module: row.module, actions: ordered(ticked[row.module] ?? []) })),
  };
}
