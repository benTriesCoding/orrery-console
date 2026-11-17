// 13.6 stress check (D-196): the live dashboard of a very busy region - 30 vehicles, and the
// events of 2,000 calls a day at 60x speed: about 40 events and 10 call updates a second -
// stays smooth, the event log keeps its latest 200 events, and memory does not grow.
// Like dashboard-load.check.ts, the page's WebSocket is answered by the test. CHECK_MINUTES
// (default 2) sets how long it runs.
import { expect, test } from "@playwright/test";

import { signIn } from "../support";

const VEHICLES = 30;
const EVENTS_PER_SECOND = 40;
const CALL_UPDATES_PER_SECOND = 10;
const MINUTES = Number(process.env.CHECK_MINUTES ?? "2");
const MIN_FPS = 30;
const MAX_GROWTH_MB = 10;
const MAX_EVENTS = 200;

type Json = Record<string, unknown>;

const STEPS: [string, (vehicle: string, stop: string) => Json][] = [
  ["vehicle_arrived", (vehicle, stop) => ({ vehicle, stop })],
  ["passenger_boarded", (vehicle, stop) => ({ vehicle, stop, party_size: 1 })],
  ["vehicle_departed", (vehicle, stop) => ({ vehicle, stop, next_stop: stop })],
  ["dispatch_assigned", (vehicle) => ({ vehicle, est_wait_s: 360 })],
  ["passenger_alighted", (vehicle, stop) => ({ vehicle, stop, party_size: 2 })],
  ["call_cancelled", () => ({ by: "rider", reason: "quote_declined", est_wait_s: 1800 })],
];

test("the event log keeps up with a very busy region at 60x", async ({ page }, info) => {
  test.setTimeout((MINUTES + 3) * 60_000);
  await signIn(page, "admin");
  const regions = (await (await page.request.get("/api/v1/regions")).json()) as Json[];
  const region = regions.find((item) => item.code === "DJ") as Json;
  const real = (await (
    await page.request.get(`/api/v1/live/snapshot?region_id=${String(region.id)}`)
  ).json()) as Json;

  const baseVehicles = real.vehicles as Json[];
  const baseStates = real.live_states as Json[];
  const stops = ["DJ1", "DJ7", "DJ14", "DJ22", "DJ40"];
  const center = region.map_center as { lat: number; lng: number };
  const vehicles: Json[] = [];
  const states: Json[] = [];
  for (let index = 0; index < VEHICLES; index += 1) {
    const id = `busy-${index}`;
    vehicles.push({
      ...(baseVehicles[index % baseVehicles.length] as Json),
      id,
      display_name: `B${String(index).padStart(2, "0")}`,
    });
    states.push({
      ...(baseStates[index % baseStates.length] as Json),
      vehicle_id: id,
      status: "in_service",
      lat: center.lat + (((index * 37) % 60) - 30) * 0.0005,
      lng: center.lng + (((index * 53) % 60) - 30) * 0.0005,
    });
  }
  const snapshot = { ...real, vehicles, live_states: states, active_calls: [], recent_events: [] };
  const call = (number: number): Json => ({
    id: `busy-call-${number % 400}`,
    region_id: region.id,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    fleet_type: "drt",
    passenger_id: `p${number % 2000}`,
    booking_type: "on_demand",
    channel: "app",
    requested_at: new Date().toISOString(),
    pickup_stop_id: "busy-stop",
    dropoff_stop_id: "busy-stop",
    party_size: 1,
    status: number % 3 === 0 ? "completed" : "assigned",
    vehicle_id: `busy-${number % VEHICLES}`,
  });
  let sent = 0;
  let tick = 0;

  await page.routeWebSocket(/\/api\/v1\/live\/ws/, (socket) => {
    socket.send(JSON.stringify({ type: "snapshot", ts: new Date().toISOString(), data: snapshot }));
    const timer = setInterval(() => {
      tick += 1;
      const ts = new Date().toISOString();
      const moved = states.map((state, index) => ({
        ...state,
        lat: (state.lat as number) + Math.sin((tick + index) / 10) * 0.0003,
        lng: (state.lng as number) + Math.cos((tick + index) / 10) * 0.0003,
        updated_at: ts,
      }));
      socket.send(JSON.stringify({ type: "positions", ts, data: moved }));
      for (let n = 0; n < EVENTS_PER_SECOND; n += 1) {
        sent += 1;
        const [type, params] = STEPS[sent % STEPS.length] as (typeof STEPS)[number];
        const vehicle = vehicles[sent % VEHICLES] as Json;
        const stop = stops[sent % stops.length] ?? "DJ1";
        const event = {
          id: `busy-event-${sent}`,
          region_id: region.id,
          created_at: ts,
          updated_at: ts,
          ts,
          type,
          vehicle_id: vehicle.id,
          stop_id: null,
          call_id: null,
          passenger_ids: [],
          params: params(String(vehicle.display_name), stop),
        };
        socket.send(JSON.stringify({ type: "event", ts, data: event }));
      }
      for (let n = 0; n < CALL_UPDATES_PER_SECOND; n += 1) {
        socket.send(JSON.stringify({ type: "call_update", ts, data: call(tick * 10 + n) }));
      }
    }, 1_000);
    socket.onClose(() => clearInterval(timer));
  });
  await page.reload();
  await expect(page.locator(".leaflet-marker-icon.orrery-vehicle")).toHaveCount(VEHICLES, {
    timeout: 30_000,
  });
  await expect(page.locator(".orrery-event").first()).toBeVisible({ timeout: 30_000 });

  await page.evaluate(() => {
    const w = window as unknown as { fps: number[]; long: number[] };
    w.fps = [];
    w.long = [];
    let frames = 0;
    let second = performance.now();
    const count = (now: number) => {
      frames += 1;
      if (now - second >= 1_000) {
        w.fps.push(frames);
        frames = 0;
        second = now;
      }
      requestAnimationFrame(count);
    };
    requestAnimationFrame(count);
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        w.long.push(entry.duration);
      }
    }).observe({ type: "longtask" });
  });

  const cdp = await page.context().newCDPSession(page);
  const heapMb = async () => {
    await cdp.send("HeapProfiler.collectGarbage");
    const { usedSize } = (await cdp.send("Runtime.getHeapUsage")) as { usedSize: number };
    return usedSize / 1024 / 1024;
  };
  await page.waitForTimeout(15_000); // warm-up
  const heapStart = await heapMb();
  await page.waitForTimeout(MINUTES * 60_000);
  const heapEnd = await heapMb();
  const rows = await page.locator(".orrery-event").count();
  const newest = await page.locator(".orrery-event").first().innerText();

  const { fps, long } = await page.evaluate(() => {
    const w = window as unknown as { fps: number[]; long: number[] };
    return { fps: w.fps, long: w.long };
  });
  const sorted = [...fps.slice(15)].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  const slowest = sorted[0] ?? 0;
  const longest = Math.max(0, ...long);
  const summary =
    `${VEHICLES} vehicles, ${sent} events and ${tick * CALL_UPDATES_PER_SECOND} call updates ` +
    `over ${MINUTES} min: median ${median} fps (slowest second ${slowest} fps), ` +
    `longest task ${Math.round(longest)} ms, ${rows} events listed, ` +
    `memory ${heapStart.toFixed(1)} MB -> ${heapEnd.toFixed(1)} MB`;
  console.log(summary);
  await info.attach("event-log-load.txt", { body: summary, contentType: "text/plain" });

  expect(median, "median frames per second").toBeGreaterThanOrEqual(MIN_FPS);
  expect(rows, "events listed").toBe(MAX_EVENTS);
  expect(newest, "the newest event is a sentence").toMatch(/\d:\d\d:\d\d/);
  expect(heapEnd - heapStart, "memory growth in MB").toBeLessThan(MAX_GROWTH_MB);
});
