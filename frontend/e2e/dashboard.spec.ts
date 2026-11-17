// requirements 13.1 "dashboard shows moving vehicles" (FR-DASH-01..03): the live map draws the
// region's vehicles and their markers move as the simulation sends positions.
// At night the simulation makes few calls (D-115), so the test first registers a staff call
// through the API: a vehicle is then sure to drive to its pickup, whatever the time.
import { expect, type Page, test } from "@playwright/test";

import { password, USERS } from "./support";

type Json = Record<string, unknown>;

async function registerCall(page: Page): Promise<void> {
  const login = await page.request.post("/api/v1/auth/login", {
    data: { username: USERS.admin.username, password: password("admin") },
  });
  expect(login.ok()).toBe(true);
  const headers = { "X-CSRF-Token": String(((await login.json()) as Json).csrf_token) };
  const regions = (await (await page.request.get("/api/v1/regions")).json()) as Json[];
  const regionId = String(regions.find((region) => region.code === "DJ")?.id);
  const query = `region_id=${regionId}&page_size=100`;
  const stops = ((await (await page.request.get(`/api/v1/stops?${query}`)).json()) as Json)
    .items as Json[];
  const usable = stops.filter(
    (stop) => stop.status !== "inactive" && stop.call_type !== "reservation",
  );
  const riders = ((await (await page.request.get(`/api/v1/passengers?${query}`)).json()) as Json)
    .items as Json[];
  const rider = riders.find((item) => item.status === "active") as Json;
  const call = await page.request.post(`/api/v1/calls?region_id=${regionId}`, {
    headers,
    data: {
      passenger_id: rider.id,
      booking_type: "on_demand",
      channel: "phone",
      party_size: 1,
      pickup_stop_id: usable[0]?.id,
      dropoff_stop_id: usable[usable.length - 1]?.id,
    },
  });
  expect(call.status()).toBe(201);
}

test("the live dashboard shows the vehicles moving", async ({ page }) => {
  await page.goto("/login");
  await registerCall(page);
  // The API sign-in above is the browser's session too (same cookies): open the dashboard.
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Live dashboard" })).toBeVisible();

  const vehicles = page.locator(".leaflet-marker-icon.orrery-vehicle");
  await expect(vehicles).toHaveCount(7); // DJ01-DJ06 and the test vehicle DJ-T

  const positions = () =>
    // Leaflet places each marker with a CSS transform in its style attribute.
    vehicles.evaluateAll((markers) => markers.map((marker) => marker.getAttribute("style") ?? ""));
  const first = await positions();
  // The simulation runs at 10x in the tests; the vehicle sent to the call shifts in seconds.
  await expect
    .poll(async () => (await positions()).filter((place, index) => place !== first[index]).length, {
      timeout: 45_000,
      intervals: [1_000],
    })
    .toBeGreaterThan(0);
});
