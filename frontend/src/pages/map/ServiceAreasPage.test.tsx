// Map > Service areas (FR-MAP-01/02) in the whole app: the list with region, name in every
// language, kind, description, Copy GeoJSON, show on map and registered; the map of the
// ticked areas; ticking a box (administrators) and editing in the drawer; and a region
// official, who sees the same page read-only.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import type { ServiceArea } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse, multipartFields, problemResponse } from "../../test/fetch";
import { page } from "../../test/fleet";
import { serviceArea } from "../../test/live";

type User = ReturnType<typeof userEvent.setup>;

function areas(): ServiceArea[] {
  return [
    {
      ...serviceArea("a1"),
      name: { ko: "데모 권역", en: "Demo area" },
      description: "Invented demo zone",
    },
    {
      ...serviceArea("a2", "green_zone"),
      name: { ko: "공원 띠", en: "Park strip" },
      visible_on_map: false,
    },
  ];
}

interface AreaCalls {
  listQueries: URLSearchParams[];
  patches: { id: string; body: unknown }[];
  created: unknown[];
  imports: { dryRun: string | null }[];
  exportQueries: URLSearchParams[];
}

const PLAN = {
  file_name: "zones.geojson",
  created: 1,
  updated: 1,
  items: [
    {
      index: 0,
      action: "update",
      area_id: "a1",
      area: { ...serviceArea("a1"), name: { ko: "데모 권역", en: "Demo area" } },
    },
    {
      index: 1,
      action: "create",
      area_id: null,
      area: { ...serviceArea("x", "green_zone"), name: { ko: "새 공원", en: "New park" } },
    },
  ],
};

/** `badFile`: the import answers as for a file with problems. (The file's content cannot
 * decide it: Node 24's fetch sends a jsdom File empty, see multipartFields.) */
function areasBackend(user = USERS.admin, { badFile = false } = {}): AreaCalls {
  const calls: AreaCalls = {
    listQueries: [],
    patches: [],
    created: [],
    imports: [],
    exportQueries: [],
  };
  const stored = areas();
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/service-areas": (request) => {
        calls.listQueries.push(new URL(request.url).searchParams);
        return jsonResponse(page(stored));
      },
      "POST /api/v1/service-areas": async (request) => {
        const body = (await request.json()) as Partial<ServiceArea>;
        calls.created.push(body);
        return jsonResponse({ ...serviceArea("a3"), ...body }, 201);
      },
      "POST /api/v1/service-areas/import": async (request) => {
        const dryRun = new URL(request.url).searchParams.get("dry_run");
        expect(await multipartFields(request)).toHaveProperty("file");
        calls.imports.push({ dryRun });
        if (badFile) {
          return problemResponse(422, "validation", {
            errors: [
              { field: "features.1.geometry", message: "x", code: "self_intersection" },
              { field: "features.2.kind", message: "x", code: "enum" },
            ],
          });
        }
        return jsonResponse(PLAN);
      },
      "GET /api/v1/service-areas/export": (request) => {
        calls.exportQueries.push(new URL(request.url).searchParams);
        return new Response(new Blob(["{}"]), {
          status: 200,
          headers: {
            "Content-Disposition": 'attachment; filename="service_areas_DJ_20261023-1800.geojson"',
          },
        });
      },
      ...Object.fromEntries(
        stored.map((area) => [
          `PATCH /api/v1/service-areas/${area.id}`,
          async (request: Request) => {
            const body = (await request.json()) as Partial<ServiceArea>;
            calls.patches.push({ id: area.id, body });
            const index = stored.findIndex((item) => item.id === area.id);
            stored[index] = { ...stored[index], ...body } as ServiceArea;
            return jsonResponse(stored[index]);
          },
        ]),
      ),
    },
  });
  return calls;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
  Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("ServiceAreasPage", () => {
  it("lists the areas and maps the ticked ones", async () => {
    areasBackend();
    renderAppAt("/map/areas");

    const first = await rowWith("Demo area");
    expect(within(first).getByText("데모 권역")).toBeInTheDocument(); // the other language
    expect(within(first).getByText("Service boundary")).toBeInTheDocument();
    expect(within(first).getByText("Invented demo zone")).toBeInTheDocument();
    expect(
      within(first).getByRole("checkbox", { name: "Show Demo area on the map" }),
    ).toBeChecked();
    const second = await rowWith("Park strip");
    expect(
      within(second).getByRole("checkbox", { name: "Show Park strip on the map" }),
    ).not.toBeChecked();
    expect(
      screen.getByText("The map shows 1 of the 2 areas in the list (the ticked ones)."),
    ).toBeInTheDocument();
    expect(document.querySelectorAll("path.leaflet-interactive")).toHaveLength(1);
  });

  it("saves a ticked box at once and keeps the row closed", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    const second = await rowWith("Park strip");

    await user.click(within(second).getByRole("checkbox", { name: "Show Park strip on the map" }));

    await waitFor(() =>
      expect(calls.patches).toEqual([{ id: "a2", body: { visible_on_map: true } }]),
    );
    expect(await screen.findByText("Park strip is shown on the maps.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("copies an area's GeoJSON", async () => {
    areasBackend();
    const user = setupUser();
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    renderAppAt("/map/areas");
    const first = await rowWith("Demo area");

    await user.click(within(first).getByRole("button", { name: "Copy the GeoJSON of Demo area" }));

    expect(
      await screen.findByText("The GeoJSON of Demo area is on the clipboard."),
    ).toBeInTheDocument();
    const copied = JSON.parse(writeText.mock.calls[0]?.[0] ?? "{}") as Record<string, unknown>;
    expect(copied).toMatchObject({ type: "Feature", properties: { kind: "boundary" } });
  });

  it("edits an area in its drawer and sends only the changes", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await user.click(await rowWith("Demo area"));

    const drawer = await screen.findByRole("dialog");
    const english = within(drawer).getByLabelText("Name (English)");
    await user.clear(english);
    await user.type(english, "Science district");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    await waitFor(() =>
      expect(calls.patches).toEqual([
        { id: "a1", body: { name: { ko: "데모 권역", en: "Science district" } } },
      ]),
    );
  });

  it("asks for the region's own language", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await user.click(await rowWith("Demo area"));

    const drawer = await screen.findByRole("dialog");
    await user.clear(within(drawer).getByLabelText("Name (한국어)"));
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    expect(await within(drawer).findByText("This field is required.")).toBeInTheDocument();
    expect(calls.patches).toEqual([]);
  });

  it("shows region officials the same page read-only", async () => {
    areasBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/map/areas");

    const first = await rowWith("Demo area");
    expect(
      within(first).getByRole("checkbox", { name: "Show Demo area on the map" }),
    ).toBeDisabled();
    await user.click(first);
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getByLabelText("Name (English)")).toBeDisabled();
    expect(within(drawer).queryByText("Save", { selector: "button *" })).not.toBeInTheDocument();
    expect(screen.queryByText("Register area", { selector: "button *" })).not.toBeInTheDocument();
    expect(screen.queryByText("Import GeoJSON", { selector: "button *" })).not.toBeInTheDocument();
  });

  it("registers an area drawn on the map", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await rowWith("Demo area");

    await user.click(screen.getByText("Register area", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Name (한국어)"), "시험 권역");
    const map = within(drawer).getByRole("region", { name: "Map for drawing the area" });
    const container = map.querySelector(".leaflet-container") as HTMLElement;
    for (const [x, y] of [
      [10, 10],
      [60, 10],
      [60, 60],
    ]) {
      fireEvent.click(container, { clientX: x, clientY: y });
    }
    expect(within(drawer).getByText("3 corners")).toBeInTheDocument();
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    await waitFor(() => expect(calls.created).toHaveLength(1));
    const body = calls.created[0] as ServiceArea;
    expect(body.name).toEqual({ ko: "시험 권역" });
    expect(body.kind).toBe("other");
    const ring = body.geometry.coordinates[0] as number[][];
    expect(ring).toHaveLength(4);
    expect(ring[3]).toEqual(ring[0]); // closed
  });

  it("undoes the latest change, also a corner inserted between two others", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await rowWith("Demo area");

    await user.click(screen.getByText("Register area", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Name (한국어)"), "시험 권역");
    const map = within(drawer).getByRole("region", { name: "Map for drawing the area" });
    const container = map.querySelector(".leaflet-container") as HTMLElement;
    const undo = () => within(drawer).getByText("Undo", { selector: "button *" });
    expect(undo().closest("button")).toBeDisabled(); // nothing to undo yet
    for (const [x, y] of [
      [10, 10],
      [60, 10],
      [60, 60],
    ]) {
      fireEvent.click(container, { clientX: x, clientY: y });
    }
    const corners = () =>
      [...map.querySelectorAll(".orrery-corner")].map((corner) => corner.getAttribute("style"));
    const drawn = corners();
    const handle = map.querySelector(".orrery-midpoint") as HTMLElement;
    fireEvent.click(handle);
    expect(within(drawer).getByText("4 corners")).toBeInTheDocument();

    await user.click(undo());
    expect(within(drawer).getByText("3 corners")).toBeInTheDocument();
    expect(corners()).toEqual(drawn); // the inserted corner went, the clicked ones stayed
    await user.click(within(drawer).getByText("Clear", { selector: "button *" }));
    expect(within(drawer).getByText("No corners yet")).toBeInTheDocument();
    await user.click(undo());
    expect(within(drawer).getByText("3 corners")).toBeInTheDocument();
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    await waitFor(() => expect(calls.created).toHaveLength(1));
    const ring = (calls.created[0] as ServiceArea).geometry.coordinates[0] as number[][];
    expect(ring).toHaveLength(4); // the three corners clicked, closed
    expect(ring[3]).toEqual(ring[0]);
  });

  it("asks for a polygon before saving a new area", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await rowWith("Demo area");

    await user.click(screen.getByText("Register area", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Name (한국어)"), "시험 권역");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    expect(await within(drawer).findByText("Draw at least three corners.")).toBeInTheDocument();
    expect(calls.created).toEqual([]);
  });

  it("checks a GeoJSON file first and imports it on request", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas");
    await rowWith("Demo area");

    await user.click(screen.getByText("Import GeoJSON", { selector: "button *" }));
    const dialog = await screen.findByRole("dialog");
    const input = dialog.querySelector("input[type=file]") as HTMLInputElement;
    await user.upload(input, new File(['{"type":"FeatureCollection"}'], "zones.geojson"));

    expect(
      await within(dialog).findByText("Ready to import: 1 new area, 1 change."),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("New park")).toBeInTheDocument();
    expect(within(dialog).getByText("Update")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Import" }));

    expect(await screen.findByText("Imported: 1 new area, 1 change.")).toBeInTheDocument();
    expect(calls.imports.map((call) => call.dryRun)).toEqual(["true", "false"]);
  });

  it("lists every problem of a file that cannot be imported", async () => {
    areasBackend(USERS.admin, { badFile: true });
    const user = setupUser();
    renderAppAt("/map/areas");
    await rowWith("Demo area");

    await user.click(screen.getByText("Import GeoJSON", { selector: "button *" }));
    const dialog = await screen.findByRole("dialog");
    const input = dialog.querySelector("input[type=file]") as HTMLInputElement;
    await user.upload(input, new File(['{"broken": true}'], "broken.geojson"));

    expect(
      await within(dialog).findByText(
        "Area 2 – Polygon: The outline crosses itself. Move the corners so that the sides do not cross.",
      ),
    ).toBeInTheDocument();
    expect(within(dialog).getByText(/^Area 3 – Kind:/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Import" })).toBeDisabled();
  });

  it("exports the filtered list as GeoJSON", async () => {
    const calls = areasBackend();
    const user = setupUser();
    renderAppAt("/map/areas?kind=boundary");
    await rowWith("Demo area");

    await user.click(screen.getByText("Export GeoJSON", { selector: "button *" }));

    expect(
      await screen.findByText("Saved service_areas_DJ_20261023-1800.geojson"),
    ).toBeInTheDocument();
    expect(calls.exportQueries[0]?.get("kind")).toBe("boundary");
  });
});
