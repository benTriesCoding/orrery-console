// 12.4 load check (NFR-PERF-03): the live dashboard with 200 vehicles that all report a
// new position every second stays smooth, and its memory does not grow.
// The page's WebSocket is answered by the test (Playwright's routeWebSocket): a snapshot
// built from the real one, with the demo fleet copied to 200 vehicles, then a positions
// message for all 200 every second. CHECK_MINUTES (default 2) sets how long it runs; the
// requirements ask for 8 hours, which this check samples (a leak shows as steady growth).
import { expect, test } from "@playwright/test";

import { signIn } from "../support";

const VEHICLES = 200;
const MINUTES = Number(process.env.CHECK_MINUTES ?? "2");
const MIN_FPS = 30;
const MAX_GROWTH_MB = 10;

type Json = Record<string, unknown>;

test("the dashboard stays smooth with 200 vehicles moving every second", async ({ page }, info) => {
  test.setTimeout((MINUTES + 3) * 60_000);
  await signIn(page, "admin");
  const regions = (await (await page.request.get("/api/v1/regions")).json()) as Json[];
  const region = regions.find((item) => item.code === "DJ") as Json;
  const real = (await (
    await page.request.get(`/api/v1/live/snapshot?region_id=${String(region.id)}`)
  ).json()) as Json;

  // 200 vehicles: copies of the demo fleet with their own IDs, names and places.
  const baseVehicles = real.vehicles as Json[];
  const baseStates = real.live_states as Json[];
  const center = region.map_center as { lat: number; lng: number };
  const vehicles: Json[] = [];
  const states: Json[] = [];
  for (let index = 0; index < VEHICLES; index += 1) {
    const id = `load-${index}`;
    const vehicle = baseVehicles[index % baseVehicles.length] as Json;
    const state = baseStates[index % baseStates.length] as Json;
    vehicles.push({ ...vehicle, id, display_name: `L${String(index).padStart(3, "0")}` });
    states.push({
      ...state,
      vehicle_id: id,
      status: "in_service",
      lat: center.lat + (((index * 37) % 200) - 100) * 0.0002,
      lng: center.lng + (((index * 53) % 200) - 100) * 0.0002,
    });
  }
  const snapshot = { ...real, vehicles, live_states: states, active_calls: [], drivers: [] };
  let tick = 0;

  await page.routeWebSocket(/\/api\/v1\/live\/ws/, (socket) => {
    socket.send(JSON.stringify({ type: "snapshot", ts: new Date().toISOString(), data: snapshot }));
    const timer = setInterval(() => {
      tick += 1;
      const moved = states.map((state, index) => ({
        ...state,
        lat: (state.lat as number) + Math.sin((tick + index) / 10) * 0.0003,
        lng: (state.lng as number) + Math.cos((tick + index) / 10) * 0.0003,
        heading: (tick * 6 + index * 7) % 360,
        updated_at: new Date().toISOString(),
      }));
      socket.send(JSON.stringify({ type: "positions", ts: new Date().toISOString(), data: moved }));
    }, 1_000);
    socket.onClose(() => clearInterval(timer));
  });
  await page.reload();
  await expect(page.locator(".leaflet-marker-icon.orrery-vehicle")).toHaveCount(VEHICLES, {
    timeout: 30_000,
  });

  // Frames per second and long tasks, counted inside the page.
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
  await page.waitForTimeout(15_000); // warm-up: first layout, tiles, fonts
  const heapStart = await heapMb();
  await page.waitForTimeout(MINUTES * 60_000);
  const heapEnd = await heapMb();

  const { fps, long } = await page.evaluate(() => {
    const w = window as unknown as { fps: number[]; long: number[] };
    return { fps: w.fps, long: w.long };
  });
  const sorted = [...fps.slice(15)].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  const slowest = sorted[0] ?? 0;
  const longest = Math.max(0, ...long);
  const summary =
    `${VEHICLES} vehicles, ${tick} position messages over ${MINUTES} min: ` +
    `median ${median} fps (slowest second ${slowest} fps), longest task ${Math.round(longest)} ms, ` +
    `memory ${heapStart.toFixed(1)} MB -> ${heapEnd.toFixed(1)} MB`;
  console.log(summary);
  await info.attach("dashboard-load.txt", { body: summary, contentType: "text/plain" });

  expect(median, "median frames per second").toBeGreaterThanOrEqual(MIN_FPS);
  expect(heapEnd - heapStart, "memory growth in MB").toBeLessThan(MAX_GROWTH_MB);
});
