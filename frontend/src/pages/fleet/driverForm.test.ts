// The driver form's helpers: values, the POST and PATCH bodies, vehicles per operator, rules.
import { describe, expect, it } from "vitest";

import { applyLocale, i18n } from "../../i18n";
import { driver } from "../../test/fleet";
import { DJ_EN } from "../../test/formatContexts";
import { vehicle } from "../../test/live";
import {
  changedDriverFields,
  driverRules,
  driverValues,
  newDriverValues,
  toDriverIn,
  vehiclesOf,
} from "./driverForm";

describe("driver values", () => {
  const stored = driver("d1", "Test Driver", { default_vehicle_id: "v1" });

  it("turns a stored driver into form values and a new one into a POST body", () => {
    const values = driverValues(stored);

    expect(values).toEqual({
      operator_id: "operator-hanbit",
      name: "Test Driver",
      phone: "010-****-0001",
      default_vehicle_id: "v1",
    });
    expect(toDriverIn({ ...values, default_vehicle_id: undefined })).toEqual({
      ...values,
      default_vehicle_id: null, // a cleared select means "no default vehicle"
      fleet_type: "drt",
      is_active: true,
    });
    expect(newDriverValues(["operator-hanbit"])).toEqual({ operator_id: "operator-hanbit" });
    expect(newDriverValues(["a", "b"])).toEqual({ operator_id: undefined });
  });

  it("sends only what changed, with a cleared vehicle as null and never the masked phone", () => {
    const values = { ...driverValues(stored), name: "Renamed", default_vehicle_id: undefined };

    expect(changedDriverFields(stored, values)).toEqual({
      name: "Renamed",
      default_vehicle_id: null,
    });
    expect(changedDriverFields(stored, driverValues(stored))).toEqual({});
  });

  it("offers only the chosen operator's vehicles", () => {
    const vehicles = [vehicle("v1"), { ...vehicle("v2"), operator_id: "operator-b" }];

    expect(vehiclesOf(vehicles, "operator-b").map((item) => item.id)).toEqual(["v2"]);
    expect(vehiclesOf(vehicles, undefined)).toEqual([]);
  });

  it("leaves out inactive vehicles, except the driver's current one", () => {
    const vehicles = [
      vehicle("v1"),
      { ...vehicle("v2"), status: "inactive" as const },
      { ...vehicle("v3"), status: "maintenance" as const },
    ];

    expect(vehiclesOf(vehicles, "operator-hanbit").map((item) => item.id)).toEqual(["v1", "v3"]);
    expect(vehiclesOf(vehicles, "operator-hanbit", "v2").map((item) => item.id)).toEqual([
      "v1",
      "v2",
      "v3",
    ]);
  });
});

describe("driverRules", () => {
  it("checks mobile numbers, but keeps an unchanged masked one", async () => {
    applyLocale("en");
    const rules = driverRules(i18n.t.bind(i18n), { ctx: DJ_EN, storedPhone: "010-****-0001" });
    const check = async (value: string) => {
      const rule = rules.phone[1];
      if (typeof rule !== "object" || !("validator" in rule) || !rule.validator) {
        throw new Error("no validator");
      }
      try {
        await rule.validator({} as never, value, () => undefined);
        return null;
      } catch (error) {
        return (error as Error).message;
      }
    };

    expect(await check("010-0000-0008")).toBeNull();
    expect(await check("010-****-0001")).toBeNull();
    expect(await check("010")).toBe("Enter a valid phone number.");
  });
});
