// The operator form's helpers: licence file checks, values, the PATCH body and the rules.
import { describe, expect, it } from "vitest";

import { applyLocale, i18n } from "../../i18n";
import { DJ_EN } from "../../test/formatContexts";
import { operator } from "../../test/fleet";
import {
  changedDetails,
  licenseFileProblem,
  operatorRules,
  operatorValues,
  toOperatorDetails,
} from "./operatorForm";

function fileOf(name: string, type: string, size: number): File {
  return new File([new Uint8Array(size)], name, { type });
}

/** Run one rule list's validators like the form does; resolves to the first message or null. */
async function check(rules: ReturnType<typeof operatorRules>["phone"], value: unknown) {
  for (const rule of rules) {
    if (typeof rule === "object" && "validator" in rule && rule.validator) {
      try {
        await rule.validator({} as never, value, () => undefined);
      } catch (error) {
        return (error as Error).message;
      }
    }
  }
  return null;
}

describe("licenseFileProblem", () => {
  it("accepts PDF, JPG and PNG up to 5 MB", () => {
    expect(licenseFileProblem(fileOf("a.pdf", "application/pdf", 10))).toBeNull();
    expect(licenseFileProblem(fileOf("a.jpg", "image/jpeg", 10))).toBeNull();
    expect(licenseFileProblem(fileOf("a.png", "", 10))).toBeNull(); // no type: by extension
    expect(licenseFileProblem(fileOf("a.pdf", "application/pdf", 5 * 1024 * 1024))).toBeNull();
  });

  it("refuses other types, empty files and files over 5 MB", () => {
    expect(licenseFileProblem(fileOf("a.svg", "image/svg+xml", 10))).toBe("file_type");
    expect(licenseFileProblem(fileOf("a.exe", "", 10))).toBe("file_type");
    expect(licenseFileProblem(fileOf("a.pdf", "application/pdf", 0))).toBe("file_type");
    expect(licenseFileProblem(fileOf("a.pdf", "application/pdf", 5 * 1024 * 1024 + 1))).toBe(
      "file_too_large",
    );
  });
});

describe("operator values", () => {
  const stored = { ...operator("op-1", "Hanbit Transit"), phone: "042-***-0000" };

  it("turns a stored operator into form values and a new one into a POST body", () => {
    const values = operatorValues(stored);

    expect(values).toEqual({
      name: "Hanbit Transit",
      address: "1 Test-ro (fictional)",
      phone: "042-***-0000",
      business_reg_no: "000-00-00000",
    });
    expect(toOperatorDetails({ ...values, file: fileOf("a.pdf", "application/pdf", 1) })).toEqual(
      { ...values, fleet_type: "drt" }, // the file is uploaded separately
    );
  });

  it("sends only the changed details, never the masked phone", () => {
    const values = { ...operatorValues(stored), name: "Hanbit Transit Co." };

    expect(changedDetails(stored, values)).toEqual({ name: "Hanbit Transit Co." });
    expect(changedDetails(stored, operatorValues(stored))).toEqual({});
  });
});

describe("operatorRules", () => {
  it("checks phones with the region's country, but keeps an unchanged masked phone", async () => {
    applyLocale("en");
    const rules = operatorRules(i18n.t.bind(i18n), { ctx: DJ_EN, storedPhone: "042-***-0000" });

    expect(await check(rules.phone, "042-555-0107")).toBeNull();
    expect(await check(rules.phone, "042-***-0000")).toBeNull();
    expect(await check(rules.phone, "12")).toBe("Enter a valid phone number.");
  });

  it("explains a refused licence file", async () => {
    applyLocale("en");
    const rules = operatorRules(i18n.t.bind(i18n), { ctx: DJ_EN });
    const big = fileOf("a.pdf", "application/pdf", 5 * 1024 * 1024 + 1);

    expect(await check(rules.file, undefined)).toBeNull();
    expect(await check(rules.file, big)).toBe("The file can be at most 5 MB.");
    expect(await check(rules.file, fileOf("a.gif", "image/gif", 9))).toBe(
      "Choose a PDF, JPG or PNG file.",
    );
  });
});
