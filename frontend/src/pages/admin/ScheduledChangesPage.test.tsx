// Administration > Scheduled changes (FR-ADM-01) in the whole app: the list with its tabs and
// statuses, registering a service-area file, a change's contents, deleting (one and the
// checked ones), and a region official, who only looks.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { ScheduledChange } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse, multipartFields } from "../../test/fetch";
import { operator, page } from "../../test/fleet";
import { serviceArea } from "../../test/live";

const TS = "2026-10-23T00:00:00Z";

function change(id: string, changes: Partial<ScheduledChange>): ScheduledChange {
  return {
    id,
    region_id: "region-dj",
    created_at: TS,
    updated_at: TS,
    change_type: "service_areas",
    file_name: `${id}.geojson`,
    apply_at: "2026-10-24T00:00:00Z",
    reason: `Reason ${id}`,
    status: "scheduled",
    created_by_name: "Demo Admin",
    summary: { areas_created: 1, areas_updated: 0 },
    ...changes,
  };
}

const CHANGES = [
  change("winter", {
    change_type: "schedule",
    file_name: "winter.xlsx",
    summary: { operator_name: "Hanbit", blocks: 2, vehicles: 1 },
  }),
  change("zones", {}),
  change("old", { status: "failed", failure: "unknown_vehicle", applied_at: TS }),
];

const PLAN = {
  file_name: "zones.geojson",
  created: 1,
  updated: 0,
  items: [
    {
      index: 0,
      action: "create",
      area_id: null,
      area: { ...serviceArea("x", "green_zone"), name: { ko: "새 공원", en: "New park" } },
    },
  ],
};

interface Calls {
  listQueries: URLSearchParams[];
  registered: Record<string, string>[];
  deleted: string[];
  bulk: unknown[];
  /** How often the "zones" change was fetched on its own. */
  zonesFetched: number;
}

function changesBackend(user = USERS.admin): Calls {
  const calls: Calls = { listQueries: [], registered: [], deleted: [], bulk: [], zonesFetched: 0 };
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/scheduled-changes": (request) => {
        const params = new URL(request.url).searchParams;
        calls.listQueries.push(params);
        const stage = params.get("stage");
        const shown = CHANGES.filter((item) =>
          stage === "scheduled"
            ? item.status === "scheduled"
            : stage === "applied"
              ? item.status !== "scheduled"
              : true,
        );
        return jsonResponse(page(shown));
      },
      "GET /api/v1/scheduled-changes/winter": () =>
        jsonResponse({
          ...CHANGES[0],
          schedule: {
            file_name: "winter.xlsx",
            operator_id: "operator-hanbit",
            vehicles: 1,
            blocks: [
              {
                row: 2,
                vehicle_id: "v1",
                vehicle_name: "DJ01",
                weekday: 0,
                start_time: "06:00",
                end_time: "12:00",
                kind: "in_service",
              },
            ],
          },
          areas: null,
        }),
      "GET /api/v1/scheduled-changes/zones": () => {
        calls.zonesFetched += 1;
        return jsonResponse({ ...CHANGES[1], schedule: null, areas: PLAN.items });
      },
      "DELETE /api/v1/scheduled-changes/zones": () => {
        calls.deleted.push("zones");
        return new Response(null, { status: 204 });
      },
      "POST /api/v1/scheduled-changes/bulk": async (request) => {
        calls.bulk.push(await request.json());
        return jsonResponse({ deleted: 2 });
      },
      "POST /api/v1/service-areas/import": () => jsonResponse(PLAN),
      "POST /api/v1/scheduled-changes": async (request) => {
        const fields = await multipartFields(request);
        calls.registered.push(fields);
        return jsonResponse(change("new", { apply_at: fields.apply_at }), 201);
      },
      "GET /api/v1/operators": () => jsonResponse(page([operator("operator-hanbit", "Hanbit")])),
    },
  });
  return calls;
}

function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("ScheduledChangesPage", () => {
  it("lists changes with what they hold, and why one failed", async () => {
    changesBackend();
    renderAppAt("/admin/changes");

    const winter = await rowWith("winter.xlsx");
    expect(within(winter).getByText("Schedule")).toBeInTheDocument();
    expect(within(winter).getByText("Hanbit: 2 blocks for 1 vehicle")).toBeInTheDocument();
    expect(within(winter).getByText("Demo Admin")).toBeInTheDocument();
    const old = await rowWith("old.geojson");
    expect(within(old).getByText("Failed")).toBeInTheDocument();
    expect(
      within(old).getByText("A vehicle in the file is no longer the operator's."),
    ).toBeInTheDocument();
    // Only scheduled changes can be checked (and so deleted).
    expect(within(old).getByRole("checkbox")).toBeDisabled();
    expect(within(winter).getByRole("checkbox")).toBeEnabled();
  });

  it("filters by tab", async () => {
    const calls = changesBackend();
    const user = setupUser();
    const { router } = renderAppAt("/admin/changes");
    await rowWith("winter.xlsx");

    await user.click(screen.getByRole("tab", { name: "Applied" }));

    await waitFor(() => expect(calls.listQueries.at(-1)?.get("stage")).toBe("applied"));
    expect(router.state.location.search).toBe("?stage=applied");
    expect(screen.queryByText("winter.xlsx")).not.toBeInTheDocument();
  });

  it("registers a service-area file for a time and a reason", async () => {
    const calls = changesBackend();
    const user = setupUser();
    renderAppAt("/admin/changes");
    await rowWith("winter.xlsx");

    await user.click(screen.getByText("Register change", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.click(within(drawer).getByLabelText("Service areas"));
    const input = drawer.querySelector("input[type=file]") as HTMLInputElement;
    await user.upload(input, new File(["{}"], "zones.geojson"));
    expect(
      await within(drawer).findByText("The file is fine: 1 new area, no changes."),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("New park")).toBeInTheDocument();
    await user.type(within(drawer).getByLabelText("Reason"), "School zone");
    await user.click(within(drawer).getByText("Schedule the change", { selector: "button *" }));

    await waitFor(() => expect(calls.registered).toHaveLength(1));
    expect(calls.registered[0]).toMatchObject({
      change_type: "service_areas",
      reason: "School zone",
    });
    expect(calls.registered[0]?.operator_id).toBeUndefined();
  });

  it("shows a schedule change's week and deletes a scheduled change", async () => {
    const calls = changesBackend();
    const user = setupUser();
    renderAppAt("/admin/changes");

    await user.click(await rowWith("winter.xlsx"));
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText("DJ01")).toBeInTheDocument(); // the week view's row
    await user.click(within(drawer).getByLabelText("Close"));

    await user.click(await rowWith("zones.geojson"));
    const zones = await screen.findByRole("dialog", { name: /zones\.geojson/ });
    expect(await within(zones).findByText("New park")).toBeInTheDocument();
    await user.click(within(zones).getByText("Delete", { selector: "button *" }));
    expect((await screen.findAllByText("Delete this scheduled change?")).length).toBeGreaterThan(0);
    const confirm = [...document.querySelectorAll<HTMLElement>(".ant-modal-confirm")].at(-1)!;
    await user.click(within(confirm).getByText("Delete", { selector: "button *" }));

    await waitFor(() => expect(calls.deleted).toEqual(["zones"]));
    expect(await screen.findByText("Scheduled change deleted.")).toBeInTheDocument();
    // The list is refreshed, but the deleted change is not fetched again (that would be a 404).
    await waitFor(() => expect(calls.listQueries.length).toBeGreaterThan(1));
    expect(calls.zonesFetched).toBe(1);
  });

  it("deletes the checked changes", async () => {
    const calls = changesBackend();
    const user = setupUser();
    renderAppAt("/admin/changes");

    await user.click(within(await rowWith("winter.xlsx")).getByRole("checkbox"));
    await user.click(within(await rowWith("zones.geojson")).getByRole("checkbox"));
    const bar = screen.getByRole("toolbar", { name: /./ });
    await user.click(within(bar).getByText("Delete", { selector: "button *" }));
    const confirm = await screen.findByRole("dialog", { name: "Delete 2 scheduled changes?" });
    await user.click(within(confirm).getByText("Delete", { selector: "button *" }));

    await waitFor(() =>
      expect(calls.bulk).toEqual([{ action: "delete", ids: ["winter", "zones"] }]),
    );
    expect(await screen.findByText("2 scheduled changes deleted.")).toBeInTheDocument();
  });

  it("lets region officials look but not register or delete", async () => {
    changesBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/admin/changes");

    const zones = await rowWith("zones.geojson");
    expect(screen.queryByText("Register change", { selector: "button *" })).not.toBeInTheDocument();
    expect(within(zones).queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(zones);
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).queryByText("Delete", { selector: "button *" })).not.toBeInTheDocument();
  });
});
