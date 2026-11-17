// The navigation table against requirements Appendix A and the role permissions.
import { describe, expect, it } from "vitest";

import { USERS } from "../test/backend";
import { findPage, MODULES, PAGES, visibleModules } from "./navigation";

describe("navigation", () => {
  it("lists the 22 Appendix A pages, each at its own address", () => {
    expect(PAGES).toHaveLength(22);
    expect(new Set(PAGES.map((page) => page.path)).size).toBe(22);
  });

  it("guards every module with a '.view' permission", () => {
    for (const module of MODULES) {
      expect(module.permission).toMatch(/^[a-z_]+\.view$/);
    }
  });

  it("finds a page by address, ignoring a trailing slash", () => {
    expect(findPage("/fleet/vehicles")?.key).toBe("vehicles");
    expect(findPage("/fleet/vehicles/")?.key).toBe("vehicles");
    expect(findPage("/")?.key).toBe("dashboard");
    expect(findPage("/fleet")).toBeUndefined();
  });

  it("gives each role the modules its permissions allow", () => {
    const keys = (role: keyof typeof USERS) =>
      visibleModules(USERS[role].permissions).map((module) => module.key);

    expect(keys("admin")).toHaveLength(10);
    expect(keys("region")).not.toContain("accounts");
    expect(keys("operator")).toEqual([
      "home",
      "operations",
      "fleet",
      "map",
      "statistics",
      "administration",
    ]);
    expect(keys("counselor")).toEqual([
      "home",
      "operations",
      "fleet",
      "map",
      "customerCenter",
      "passengers",
    ]);
  });
});
