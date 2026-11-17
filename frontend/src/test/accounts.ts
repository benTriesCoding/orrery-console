// Test helpers for the Accounts page: a builder for accounts (invented test data, C-2) and a
// small fake of /accounts that records what the page asked for and changes its records,
// including each account's permission grid (the requirements 8.1 role defaults plus its own settings).
import type {
  AccountPermissions,
  AdminAccount,
  ModulePermissions,
  PermissionAction,
  PermissionModule,
  PermissionsIn,
  Role,
} from "../api/types";
import { type FetchHandler, jsonResponse, problemResponse } from "./fetch";
import { page } from "./fleet";

const TS = "2026-10-05T00:00:00Z";

export function account(
  id: string,
  username: string,
  changes: Partial<AdminAccount> = {},
): AdminAccount {
  return {
    id,
    username,
    display_name: username.replace(".", " "),
    role: "region",
    affiliation_operator_id: null,
    affiliation_operator_name: null,
    region_ids: ["region-dj"],
    default_region_id: "region-dj",
    locale: "en",
    is_active: true,
    must_change_password: false,
    is_locked: false,
    custom_permissions: false,
    last_login_at: null,
    created_at: TS,
    updated_at: TS,
    ...changes,
  };
}

// The requirements 8.1 matrix: V = view, E = create, edit and delete, X = export, R = reveal.
// prettier-ignore
const MATRIX: Record<PermissionModule, [string, string, string, string]> = {
  //                admin  region operator counselor
  dashboard:       ["V",   "V",   "V",     "V"],
  operations:      ["VEX", "VX",  "VX",    "V"],
  fleet:           ["VEX", "VX",  "VEX",   "V"],
  app_content:     ["VE",  "V",   "",      ""],
  map:             ["VEX", "V",   "V",     "V"],
  customer_center: ["VEX", "V",   "",      "VE"],
  accounts:        ["VE",  "",    "",      ""],
  passengers:      ["VEX", "V",   "",      "VE"],
  statistics:      ["VX",  "VX",  "V",     ""],
  administration:  ["VE",  "V",   "V",     ""],
  pii:             ["R",   "",    "",      ""],
};
const LETTERS: Record<string, PermissionAction[]> = {
  V: ["view"],
  E: ["create", "edit", "delete"],
  X: ["export"],
  R: ["reveal"],
};
const ROLE_COLUMN: Record<Role, number> = { admin: 0, region: 1, operator: 2, counselor: 3 };
const ORDER: PermissionAction[] = ["view", "create", "edit", "delete", "export", "reveal"];

function actionsOf(letters: string): PermissionAction[] {
  const set = new Set([...letters].flatMap((letter) => LETTERS[letter] ?? []));
  return ORDER.filter((action) => set.has(action));
}

/** An account's grid: the role's defaults, with its own settings (module -> actions). */
export function permissionGrid(
  target: AdminAccount,
  own: Partial<Record<PermissionModule, PermissionAction[]>> = {},
): AccountPermissions {
  const modules = Object.entries(MATRIX).map(([module, cells]): ModulePermissions => {
    const name = module as PermissionModule;
    const defaults = actionsOf(cells[ROLE_COLUMN[target.role]] ?? "");
    const actions = own[name];
    return {
      module: name,
      available: actionsOf(cells.join("")),
      defaults,
      actions: actions ? ORDER.filter((action) => actions.includes(action)) : defaults,
      custom: actions !== undefined,
    };
  });
  return { account_id: target.id, role: target.role, modules };
}

/** What the Accounts page sent: list queries and write bodies. */
export interface AccountCalls {
  listQueries: URLSearchParams[];
  created: unknown[];
  updated: { id: string; body: unknown }[];
  statuses: { id: string; active: boolean }[];
  resets: { id: string; body: unknown }[];
  permissions: { id: string; body: PermissionsIn }[];
}

/**
 * Fake /accounts: list (every record; the server's filtering is tested in the backend),
 * create, edit, activate, deactivate, reset-password and the permission grid for the given
 * accounts. `own` gives accounts their own permission settings to start with.
 */
export function fakeAccounts(
  accounts: AdminAccount[] = [],
  own: Record<string, Partial<Record<PermissionModule, PermissionAction[]>>> = {},
): {
  routes: Record<string, FetchHandler>;
  calls: AccountCalls;
} {
  const records = [...accounts];
  const calls: AccountCalls = {
    listQueries: [],
    created: [],
    updated: [],
    statuses: [],
    resets: [],
    permissions: [],
  };
  const settings = { ...own };
  const stored = (id: string) => records.find((item) => item.id === id);
  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/accounts": (request) => {
      calls.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(records));
    },
    "POST /api/v1/accounts": async (request) => {
      const body = (await request.json()) as Partial<AdminAccount> & { password?: string };
      calls.created.push(body);
      const fields: Partial<AdminAccount> & { password?: string } = { ...body };
      delete fields.password; // never part of an answer
      const created = account(`account-new-${records.length}`, body.username ?? "", {
        ...fields,
        must_change_password: true,
      });
      records.push(created);
      return jsonResponse(created, 201);
    },
  };
  for (const record of accounts) {
    const base = `/api/v1/accounts/${record.id}`;
    routes[`PATCH ${base}`] = async (request) => {
      const body = (await request.json()) as Partial<AdminAccount>;
      calls.updated.push({ id: record.id, body });
      return jsonResponse(Object.assign(stored(record.id) ?? record, body));
    };
    for (const active of [true, false]) {
      routes[`POST ${base}/${active ? "activate" : "deactivate"}`] = () => {
        calls.statuses.push({ id: record.id, active });
        const target = stored(record.id);
        return target
          ? jsonResponse(Object.assign(target, { is_active: active }))
          : problemResponse(404, "not-found");
      };
    }
    routes[`POST ${base}/reset-password`] = async (request) => {
      calls.resets.push({ id: record.id, body: await request.json() });
      const target = stored(record.id) ?? record;
      return jsonResponse(Object.assign(target, { must_change_password: true, is_locked: false }));
    };
    routes[`GET ${base}/permissions`] = () =>
      jsonResponse(permissionGrid(stored(record.id) ?? record, settings[record.id]));
    routes[`PUT ${base}/permissions`] = async (request) => {
      const body = (await request.json()) as PermissionsIn;
      calls.permissions.push({ id: record.id, body });
      settings[record.id] = Object.fromEntries(body.modules.map((m) => [m.module, m.actions]));
      const target = Object.assign(stored(record.id) ?? record, {
        custom_permissions: body.modules.length > 0,
      });
      return jsonResponse(permissionGrid(target, settings[record.id]));
    };
  }
  return { routes, calls };
}
