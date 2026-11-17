// App content > App versions (FR-APP-04) in the whole app: the current versions and the list,
// registering a version (with the code rule), and a registered version opening read-only.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { AppVersion, AppVersionIn } from "../../api/types";
import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { page } from "../../test/fleet";

function version(id: string, changes: Partial<AppVersion>): AppVersion {
  return {
    id,
    region_id: "region-dj",
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:00Z",
    external_ref: null,
    app: "rider",
    platform: "android",
    version_name: "1.1.0",
    version_code: 110,
    min_required_code: 100,
    download_url: "https://example.com/rider.apk",
    released_at: "2026-10-01T01:00:00Z",
    release_notes: "Reservations up to 7 days ahead.\nSmaller fixes.",
    created_by: "user-admin",
    created_by_name: "Demo Admin",
    ...changes,
  };
}

const VERSIONS = [
  version("v2", {}),
  version("v1", { version_name: "1.0.0", version_code: 100, release_notes: null }),
];

function versionsBackend(user = USERS.admin) {
  const created: AppVersionIn[] = [];
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/app-versions": () => jsonResponse(page(VERSIONS)),
      "GET /api/v1/app-versions/current": () => jsonResponse([VERSIONS[0]]),
      "POST /api/v1/app-versions": async (request) => {
        const body = (await request.json()) as AppVersionIn;
        created.push(body);
        return jsonResponse(version("v3", body), 201);
      },
    },
  });
  return created;
}

function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("AppVersionsPage", () => {
  it("shows the current versions and every version with the requirements document columns", async () => {
    versionsBackend();
    renderAppAt("/app/versions");

    expect(await screen.findByText("1.1.0 (code 110)")).toBeInTheDocument();
    expect(screen.getByText("Minimum required: 100")).toBeInTheDocument();
    const row = (await screen.findByText("1.0.0", { selector: "td, td *" })).closest(
      "tr",
    ) as HTMLElement;
    for (const text of ["Rider app", "Android", "100", "https://example.com/rider.apk"]) {
      expect(within(row).getAllByText(text).length).toBeGreaterThan(0);
    }
  });

  it("registers a version whose code is higher than the latest", async () => {
    const created = versionsBackend();
    const user = setupUser();
    renderAppAt("/app/versions");

    await user.click(await screen.findByRole("button", { name: /Register version/, hidden: true }));
    const form = await drawer("New app version");
    await user.type(within(form).getByLabelText("Version name"), "1.2.0");
    await user.type(within(form).getByLabelText("Version code"), "110");
    await user.type(within(form).getByLabelText("Minimum required code"), "110");
    await user.type(within(form).getByLabelText("Download link"), "https://example.com/1.2.apk");
    await user.click(within(form).getByRole("button", { name: "Register version", hidden: true }));
    expect(
      await within(form).findByText(
        "Must be higher than 110, the latest code of this app on this platform.",
      ),
    ).toBeInTheDocument();

    await user.clear(within(form).getByLabelText("Version code"));
    await user.type(within(form).getByLabelText("Version code"), "120");
    await user.click(within(form).getByRole("button", { name: "Register version", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(created).toEqual([
      {
        app: "rider",
        platform: "android",
        version_name: "1.2.0",
        version_code: 120,
        min_required_code: 110,
        download_url: "https://example.com/1.2.apk",
        release_notes: null,
      },
    ]);
  });

  it("opens a registered version read-only, and offers no Register to a region account", async () => {
    versionsBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/app/versions");

    await user.click(await screen.findByText("1.0.0", { selector: "td, td *" }));
    const form = await drawer("Rider app Android 1.0.0");

    expect(
      within(form).getByText("Versions are registered once and never changed."),
    ).toBeInTheDocument();
    expect(within(form).getByLabelText("Version code")).toBeDisabled();
    expect(
      within(form).queryByRole("button", { name: "Register version", hidden: true }),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /Register version/, hidden: true })).toBeNull();
  });
});
