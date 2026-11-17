// The permission editor's rules (FR-USER-03, D-144): view before anything else, Custom rows,
// changes, and a save body with only the rows that differ from the role's defaults.
import { describe, expect, it } from "vitest";

import type { ModulePermissions, PermissionModule } from "../../api/types";
import { account, permissionGrid } from "../../test/accounts";
import {
  defaultsOf,
  hasChanges,
  isCustom,
  sameActions,
  tickedFrom,
  toggle,
  toPermissionsIn,
} from "./permissionGrid";

const OFFICER = account("a1", "kim.officer"); // a region official
const ROWS = permissionGrid(OFFICER).modules;

function row(module: PermissionModule): ModulePermissions {
  return ROWS.find((item) => item.module === module) as ModulePermissions;
}

describe("permissionGrid", () => {
  it("ticks view with any other action and unticks the rest with view", () => {
    expect(toggle(row("fleet"), [], "edit", true)).toEqual(["view", "edit"]);
    expect(toggle(row("fleet"), ["view", "export"], "create", true)).toEqual([
      "view",
      "create",
      "export",
    ]);
    expect(toggle(row("fleet"), ["view", "edit", "export"], "view", false)).toEqual([]);
    expect(toggle(row("fleet"), ["view", "edit", "export"], "edit", false)).toEqual([
      "view",
      "export",
    ]);
    expect(toggle(row("pii"), [], "reveal", true)).toEqual(["reveal"]); // pii has no view
  });

  it("marks rows that differ from the role's defaults and spots changes", () => {
    const ticked = { ...tickedFrom(ROWS), fleet: ["view" as const] };

    expect(isCustom(row("fleet"), ticked)).toBe(true);
    expect(isCustom(row("map"), ticked)).toBe(false);
    expect(hasChanges(ROWS, ticked)).toBe(true);
    expect(hasChanges(ROWS, tickedFrom(ROWS))).toBe(false);
    expect(sameActions(["export", "view"], ["view", "export"])).toBe(true);
  });

  it("sends only the rows that differ, and nothing once all are back to the defaults", () => {
    const own = permissionGrid(OFFICER, { pii: ["reveal"] }).modules;
    const ticked = { ...tickedFrom(own), statistics: ["view" as const] };

    expect(toPermissionsIn(own, ticked)).toEqual({
      modules: [
        { module: "statistics", actions: ["view"] },
        { module: "pii", actions: ["reveal"] },
      ],
    });
    expect(toPermissionsIn(own, defaultsOf(own))).toEqual({ modules: [] });
    expect(hasChanges(own, defaultsOf(own))).toBe(true); // pii's own setting goes
  });
});
