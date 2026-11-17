// Map > Stops (FR-MAP-05, 06, 08, 09) in the whole app: the list with call type, category,
// status and the name in every language; filtering and exporting; a row and its marker
// selecting each other; and a region official, who may look but not export.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import type { Stop } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { page } from "../../test/fleet";
import { stop } from "../../test/live";

type User = ReturnType<typeof userEvent.setup>;

/** The options of the select whose dropdown is open. */
const OPEN_OPTIONS =
  ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option";

const STOPS: Stop[] = [
  stop("s1", 36.37, 127.35, { name: { en: "Science Gate", ko: "과학 정문" } }),
  stop("s2", 36.372, 127.352, {
    name: { en: "Pine Court", ko: "소나무 마당" },
    call_type: "reservation",
    category: "new",
    status: "temporary",
  }),
  // Named only in the region's default language (Korean): shown in Korean (FR-MAP-09).
  stop("s3", 36.368, 127.348, { name: { ko: "돌다리" }, call_type: "both", status: "inactive" }),
];

interface StopCalls {
  listQueries: URLSearchParams[];
  exportQueries: URLSearchParams[];
  created: unknown[];
  patches: { id: string; body: unknown }[];
}

function stopsBackend(user = USERS.admin): StopCalls {
  const calls: StopCalls = { listQueries: [], exportQueries: [], created: [], patches: [] };
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/stops": (request) => {
        calls.listQueries.push(new URL(request.url).searchParams);
        return jsonResponse(page(STOPS));
      },
      "POST /api/v1/stops": async (request) => {
        const body = (await request.json()) as Partial<Stop>;
        calls.created.push(body);
        return jsonResponse({ ...stop("s9", body.lat ?? 0, body.lng ?? 0), ...body }, 201);
      },
      "PATCH /api/v1/stops/s1": async (request) => {
        const body = (await request.json()) as Partial<Stop>;
        calls.patches.push({ id: "s1", body });
        return jsonResponse({ ...STOPS[0], ...body });
      },
      "GET /api/v1/stops/export": (request) => {
        calls.exportQueries.push(new URL(request.url).searchParams);
        return new Response(new Blob(["xlsx"]), {
          status: 200,
          headers: { "Content-Disposition": 'attachment; filename="stops_DJ_20261010-0930.xlsx"' },
        });
      },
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

describe("StopsPage", () => {
  it("lists stops with call type, category, status and the name in every language", async () => {
    stopsBackend();
    renderAppAt("/map/stops");

    const first = await rowWith("S1");
    expect(within(first).getByText("On-demand")).toBeInTheDocument();
    expect(within(first).getByText("Existing")).toBeInTheDocument();
    expect(within(first).getByText("Permanent")).toBeInTheDocument();
    expect(within(first).getByText("Science Gate")).toBeInTheDocument();
    expect(within(first).getByText("과학 정문")).toBeInTheDocument(); // the other language below
    const second = await rowWith("S2");
    for (const text of ["Reservation", "New", "Temporary", "Pine Court"]) {
      expect(within(second).getByText(text)).toBeInTheDocument();
    }
    const third = await rowWith("S3");
    expect(within(third).getByText("돌다리")).toBeInTheDocument();
    expect(within(third).getByText("Inactive")).toBeInTheDocument();
    expect(
      screen.getByText(
        "The map shows the 3 stops in the list. Select a stop to drag its marker to a new place.",
      ),
    ).toBeInTheDocument();
    expect(document.querySelectorAll(".leaflet-marker-icon.orrery-stop")).toHaveLength(3);
  });

  it("filters by category and exports the same list", async () => {
    const calls = stopsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/map/stops");
    await rowWith("S1");

    await user.click(screen.getByRole("combobox", { name: "Category", hidden: true }));
    const options = Array.from(document.querySelectorAll<HTMLElement>(OPEN_OPTIONS));
    await user.click(options.find((option) => option.textContent === "New") as HTMLElement);
    await user.click(screen.getByText("Search", { selector: "button *" }));

    await waitFor(() => expect(calls.listQueries.at(-1)?.get("category")).toBe("new"));
    expect(router.state.location.search).toBe("?category=new");
    await user.click(screen.getByText("Export to Excel", { selector: "button *" }));
    expect(await screen.findByText("Saved stops_DJ_20261010-0930.xlsx")).toBeInTheDocument();
    expect(calls.exportQueries[0]?.get("category")).toBe("new");
  });

  it("marks the stop of a selected row on the map", async () => {
    stopsBackend();
    const user = setupUser();
    renderAppAt("/map/stops");
    const second = await rowWith("S2");

    await user.click(second);

    expect(await screen.findByText("S2 · Pine Court")).toBeInTheDocument();
    expect(second).toHaveAttribute("aria-selected", "true");
    expect(await rowWith("S1")).toHaveAttribute("aria-selected", "false");
  });

  it("selects the row of a clicked marker", async () => {
    stopsBackend();
    renderAppAt("/map/stops");
    const third = await rowWith("S3");

    // A plain click: hovering first would open the marker's name tooltip, and Leaflet then
    // reads the pointer position, which jsdom does not have.
    const markers = document.querySelectorAll<HTMLElement>(".leaflet-marker-icon.orrery-stop");
    fireEvent.click(markers[2] as HTMLElement); // S3's marker

    await waitFor(() => expect(third).toHaveAttribute("aria-selected", "true"));
    expect(await screen.findByText("S3 · 돌다리")).toBeInTheDocument();
  });

  it("lets a region official look at the stops but not export them", async () => {
    stopsBackend(USERS.region);
    renderAppAt("/map/stops");

    await rowWith("S1");

    expect(screen.queryByText("Export to Excel")).not.toBeInTheDocument();
    expect(screen.getByText("Legend")).toBeInTheDocument();
  });

  it("places a new stop where the map is clicked, with the next free code", async () => {
    const calls = stopsBackend();
    const user = setupUser();
    renderAppAt("/map/stops");
    await rowWith("S1");

    await user.click(screen.getByText("Add stop", { selector: "button *" }));
    expect(screen.getByText("Click the map where the new stop goes.")).toBeInTheDocument();
    const map = screen.getByRole("region", { name: "Map of the listed stops" });
    fireEvent.click(map.querySelector(".leaflet-container") as HTMLElement, {
      clientX: 20,
      clientY: 20,
    });
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getByLabelText("Stop ID")).toHaveValue("S4");
    await user.type(within(drawer).getByLabelText("Name (한국어)"), "새 정류장");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    await waitFor(() => expect(calls.created).toHaveLength(1));
    expect(calls.created[0]).toMatchObject({
      code: "S4",
      name: { ko: "새 정류장" },
      direction_label: null,
      call_type: "both",
      category: "new",
      status: "temporary",
    });
  });

  it("edits a stop in its drawer and sends only the changes", async () => {
    const calls = stopsBackend();
    const user = setupUser();
    renderAppAt("/map/stops");
    const first = await rowWith("S1");

    await user.click(within(first).getByRole("button", { name: "Edit stop S1" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Direction (English)"), "towards the gate");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    await waitFor(() =>
      expect(calls.patches).toEqual([
        { id: "s1", body: { direction_label: { en: "towards the gate" } } },
      ]),
    );
  });

  it("refuses a code already used in the region", async () => {
    const calls = stopsBackend();
    const user = setupUser();
    renderAppAt("/map/stops");
    const first = await rowWith("S1");

    await user.click(within(first).getByRole("button", { name: "Edit stop S1" }));
    const drawer = await screen.findByRole("dialog");
    const code = within(drawer).getByLabelText("Stop ID");
    await user.clear(code);
    await user.type(code, "s2");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));

    expect(
      await within(drawer).findByText("This code is already used in this region."),
    ).toBeInTheDocument();
    expect(calls.patches).toEqual([]);
  });

  it("shows region officials the stop read-only and no Add stop", async () => {
    stopsBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/map/stops");
    const first = await rowWith("S1");

    expect(screen.queryByText("Add stop", { selector: "button *" })).not.toBeInTheDocument();
    await user.click(within(first).getByRole("button", { name: "View stop S1" }));
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getByLabelText("Stop ID")).toBeDisabled();
    expect(within(drawer).queryByText("Save", { selector: "button *" })).not.toBeInTheDocument();
  });
});
