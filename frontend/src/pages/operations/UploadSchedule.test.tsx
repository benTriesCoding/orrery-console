// Uploading a schedule on Operations > Schedule (FR-OPS-04) in the whole app: a file checked and
// previewed, then registered as a scheduled change for a time and a reason; a file with
// problems listed by row; and region officials, who cannot upload.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { SchedulePreview } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse, multipartFields, problemResponse } from "../../test/fetch";
import { operator, page } from "../../test/fleet";
import { vehicle } from "../../test/live";

const PREVIEW: SchedulePreview = {
  file_name: "winter.xlsx",
  operator_id: "operator-hanbit",
  vehicles: 1,
  blocks: [
    {
      row: 2,
      vehicle_id: "v1",
      vehicle_name: "V1",
      weekday: 0,
      start_time: "05:30",
      end_time: "12:00",
      kind: "in_service",
    },
    {
      row: 3,
      vehicle_id: "v1",
      vehicle_name: "V1",
      weekday: 0,
      start_time: "12:00",
      end_time: "12:30",
      kind: "break",
    },
  ],
};

interface UploadCalls {
  checks: Record<string, string>[];
  changes: Record<string, string>[];
}

/** `badFile`: the check answers as for a file with problems. (The file's content cannot
 * decide it: Node 24's fetch sends a jsdom File empty, see multipartFields.) */
function uploadBackend(user = USERS.admin, { badFile = false } = {}): UploadCalls {
  const calls: UploadCalls = { checks: [], changes: [] };
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/operators": () => jsonResponse(page([operator("operator-hanbit", "Hanbit")])),
      "GET /api/v1/vehicles": () => jsonResponse(page([vehicle("v1")])),
      "GET /api/v1/schedules": () => jsonResponse([]),
      "POST /api/v1/schedules/check": async (request) => {
        const fields = await multipartFields(request);
        calls.checks.push(fields);
        if (badFile) {
          return problemResponse(422, "validation", {
            errors: [
              { field: "rows.3.vehicle", message: "x", code: "operator_vehicle" },
              { field: "rows.5.start", message: "x", code: "overlap", params: { row: 4 } },
            ],
          });
        }
        return jsonResponse(PREVIEW);
      },
      "POST /api/v1/scheduled-changes": async (request) => {
        const fields = await multipartFields(request);
        calls.changes.push(fields);
        return jsonResponse(
          {
            id: "c1",
            region_id: "region-dj",
            created_at: "2026-10-23T00:00:00Z",
            updated_at: "2026-10-23T00:00:00Z",
            change_type: "schedule",
            file_name: "winter.xlsx",
            apply_at: fields.apply_at,
            reason: fields.reason,
            status: "scheduled",
            summary: {},
          },
          201,
        );
      },
    },
  });
  return calls;
}

function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function openUpload(user: ReturnType<typeof setupUser>, content: string) {
  renderAppAt("/operations/schedule");
  await user.click(await screen.findByText("Upload schedule", { selector: "button *" }));
  const drawer = await screen.findByRole("dialog");
  const input = drawer.querySelector("input[type=file]") as HTMLInputElement;
  await user.upload(input, new File([content], "winter.xlsx"));
  return drawer;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("Uploading a schedule", () => {
  it("previews a checked file and schedules it with a time and a reason", async () => {
    const calls = uploadBackend();
    const user = setupUser();

    const drawer = await openUpload(user, "good");

    expect(
      await within(drawer).findByText("The file is fine: 2 blocks for 1 vehicle."),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("V1")).toBeInTheDocument(); // the preview's row
    await user.type(within(drawer).getByLabelText("Reason"), "Winter timetable");
    await user.click(within(drawer).getByText("Schedule the change", { selector: "button *" }));

    await waitFor(() => expect(calls.changes).toHaveLength(1));
    const sent = calls.changes[0] ?? {};
    expect(sent).toMatchObject({
      change_type: "schedule",
      operator_id: "operator-hanbit",
      reason: "Winter timetable",
    });
    expect(sent.file).toBeDefined(); // the file goes along (jsdom does not keep its name)
    // Tomorrow at 00:00 in the region (Asia/Seoul, UTC+9) is 15:00 UTC today.
    expect(sent.apply_at).toMatch(/T15:00:00\.000Z$/);
    expect(await screen.findByText(/^The new schedule applies at /)).toBeInTheDocument();
  });

  it("lists the problems of a file by row and does not let it be scheduled", async () => {
    uploadBackend(USERS.admin, { badFile: true });
    const user = setupUser();

    const drawer = await openUpload(user, "broken");

    expect(
      await within(drawer).findByText("Row 3 – Vehicle: This is not a vehicle of the operator."),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Row 5 – Start: Overlaps the block in row 4."),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Schedule the change", { selector: "button *" }).closest("button"),
    ).toBeDisabled();
  });

  it("is not offered to region officials", async () => {
    uploadBackend(USERS.region);
    renderAppAt("/operations/schedule");

    await screen.findByText("This operator has no schedule yet.");

    expect(screen.queryByText("Upload schedule", { selector: "button *" })).not.toBeInTheDocument();
  });
});
