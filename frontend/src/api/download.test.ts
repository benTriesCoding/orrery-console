import { afterEach, describe, expect, it, vi } from "vitest";

import { problemResponse, routeFetch } from "../test/fetch";
import { api } from "./client";
import { downloadFile, fileNameFrom } from "./download";
import { isApiError } from "./problem";

describe("fileNameFrom", () => {
  it("prefers the UTF-8 name and falls back to the plain one", () => {
    expect(
      fileNameFrom(
        "attachment; filename=\"trips_DJ_20261010-0105.xlsx\"; filename*=UTF-8''trips_DJ_20261010-0105.xlsx",
      ),
    ).toBe("trips_DJ_20261010-0105.xlsx");
    expect(fileNameFrom("attachment; filename*=UTF-8''%EC%B0%A8%EB%9F%89.xlsx")).toBe("차량.xlsx");
    expect(fileNameFrom('attachment; filename="vehicles.xlsx"')).toBe("vehicles.xlsx");
    expect(fileNameFrom("attachment")).toBeNull();
    expect(fileNameFrom(null)).toBeNull();
  });
});

describe("downloadFile", () => {
  // jsdom has no object URLs; these tests add them and take them away again.
  afterEach(() => {
    Reflect.deleteProperty(URL, "createObjectURL");
    Reflect.deleteProperty(URL, "revokeObjectURL");
  });

  it("saves the file under the name the server chose", async () => {
    const create = vi.fn(() => "blob:test");
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    routeFetch({
      "GET /api/v1/vehicles/export": () =>
        new Response(new Blob(["xlsx"]), {
          status: 200,
          headers: {
            "Content-Disposition": 'attachment; filename="vehicles_DJ_20261010-0930.xlsx"',
          },
        }),
    });

    const name = await downloadFile(
      api.GET("/api/v1/vehicles/export", { params: { query: {} }, parseAs: "blob" }),
    );

    expect(name).toBe("vehicles_DJ_20261010-0930.xlsx");
    expect(create).toHaveBeenCalledTimes(1);
    expect(click).toHaveBeenCalledTimes(1);
  });

  it("turns a refused export into an ApiError with its field error", async () => {
    routeFetch({
      "GET /api/v1/trips/export": () =>
        problemResponse(422, "validation", {
          errors: [
            { field: "export", message: "too many", code: "too_many_rows", params: { max: 50000 } },
          ],
        }),
    });

    const error = await downloadFile(
      api.GET("/api/v1/trips/export", { params: { query: {} }, parseAs: "blob" }),
    ).catch((caught: unknown) => caught);

    expect(isApiError(error) && error.kind).toBe("validation");
    expect(isApiError(error) && error.fieldErrors[0]?.code).toBe("too_many_rows");
  });
});
