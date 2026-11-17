// The page inventory of requirements Appendix A as data: one entry per sidebar module, each with its
// pages, route and the permission needed to see it ("module.view", requirements 8.1). The sidebar,
// the routes, the breadcrumbs and the page titles are all built from this one list.
import type { resources } from "../i18n/resources";

type ShellText = (typeof resources)["en"]["shell"];
export type ModuleKey = keyof ShellText["module"];
export type PageKey = keyof ShellText["page"];

/** M1 = Milestone 1 page (built in Phases 4-6); M2 = shown as a placeholder until Milestone 2. */
export type Milestone = "M1" | "M2";

export interface PageDef {
  key: PageKey;
  path: string;
  milestone: Milestone;
}

export interface ModuleDef {
  key: ModuleKey;
  /** The permission that shows this module in the sidebar and opens its pages. */
  permission: string;
  pages: PageDef[];
}

export interface PageEntry extends PageDef {
  module: ModuleDef;
}

export const MODULES: ModuleDef[] = [
  {
    key: "home",
    permission: "dashboard.view",
    pages: [{ key: "dashboard", path: "/", milestone: "M1" }],
  },
  {
    key: "operations",
    permission: "operations.view",
    pages: [
      { key: "schedule", path: "/operations/schedule", milestone: "M1" },
      { key: "tripHistoryMap", path: "/operations/history/map", milestone: "M1" },
      { key: "tripHistory", path: "/operations/history", milestone: "M1" },
      { key: "operatingRules", path: "/operations/rules", milestone: "M2" },
    ],
  },
  {
    key: "fleet",
    permission: "fleet.view",
    pages: [
      { key: "operators", path: "/fleet/operators", milestone: "M1" },
      { key: "vehicles", path: "/fleet/vehicles", milestone: "M1" },
      { key: "drivers", path: "/fleet/drivers", milestone: "M1" },
    ],
  },
  {
    key: "appContent",
    permission: "app_content.view",
    pages: [
      { key: "homeContent", path: "/app/home", milestone: "M2" },
      { key: "popups", path: "/app/popups", milestone: "M2" },
      { key: "notices", path: "/app/notices", milestone: "M2" },
      { key: "appVersions", path: "/app/versions", milestone: "M2" },
      { key: "faq", path: "/app/faq", milestone: "M2" },
    ],
  },
  {
    key: "map",
    permission: "map.view",
    pages: [
      { key: "serviceAreas", path: "/map/areas", milestone: "M2" },
      { key: "stops", path: "/map/stops", milestone: "M1" },
    ],
  },
  {
    key: "customerCenter",
    permission: "customer_center.view",
    pages: [
      { key: "calls", path: "/support/calls", milestone: "M2" },
      { key: "inquiries", path: "/support/inquiries", milestone: "M2" },
    ],
  },
  {
    key: "accounts",
    permission: "accounts.view",
    pages: [{ key: "adminAccounts", path: "/accounts", milestone: "M2" }],
  },
  {
    key: "passengers",
    permission: "passengers.view",
    pages: [{ key: "passengers", path: "/passengers", milestone: "M2" }],
  },
  {
    key: "statistics",
    permission: "statistics.view",
    pages: [{ key: "statistics", path: "/statistics", milestone: "M1" }],
  },
  {
    key: "administration",
    permission: "administration.view",
    pages: [
      { key: "scheduledChanges", path: "/admin/changes", milestone: "M2" },
      { key: "serviceSuspensions", path: "/admin/suspensions", milestone: "M2" },
    ],
  },
];

export const PAGES: PageEntry[] = MODULES.flatMap((module) =>
  module.pages.map((page) => ({ ...page, module })),
);

/** The page shown at a URL path (exact match; a trailing slash is ignored). */
export function findPage(pathname: string): PageEntry | undefined {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  return PAGES.find((page) => page.path === path);
}

/** The modules a user with these permissions may see, in sidebar order. */
export function visibleModules(permissions: readonly string[]): ModuleDef[] {
  return MODULES.filter((module) => permissions.includes(module.permission));
}
