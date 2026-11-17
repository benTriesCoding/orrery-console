// Building the live state from WebSocket messages (requirements 7.3).
import { describe, expect, it } from "vitest";

import { call, kpis, liveEvent, liveState, snapshotMessage } from "../test/live";
import { applyLiveMessage, type LiveData, MAX_EVENTS } from "./liveData";

const TS = "2026-10-05T00:01:00Z";

function start(): LiveData {
  const data = applyLiveMessage(null, snapshotMessage());
  if (!data) {
    throw new Error("a snapshot always gives data");
  }
  return data;
}

describe("applyLiveMessage", () => {
  it("ignores everything before the first snapshot", () => {
    expect(applyLiveMessage(null, { type: "positions", ts: TS, data: [liveState("v1")] })).toBe(
      null,
    );
  });

  it("builds the state from a snapshot and replaces it with the next one", () => {
    const data = start();
    expect(Object.keys(data.vehicles)).toEqual(["v1", "v2"]);
    expect(Object.keys(data.states)).toEqual(["v1", "v2"]);
    expect(Object.keys(data.calls)).toEqual(["c1"]);
    expect(data.events.map((event) => event.id)).toEqual(["e1"]);

    const after = applyLiveMessage(data, snapshotMessage({ active_calls: [], recent_events: [] }));
    expect(after?.calls).toEqual({});
    expect(after?.events).toEqual([]);
  });

  it("moves only the vehicles in a positions message", () => {
    const data = start();
    const moved = liveState("v2", { lat: 36.38, status: "in_service" });

    const after = applyLiveMessage(data, { type: "positions", ts: TS, data: [moved] });

    expect(after?.states.v2).toEqual(moved);
    expect(after?.states.v1).toBe(data.states.v1);
    expect(after?.updatedAt).toBe(TS);
  });

  it("puts new events first, skips repeats and keeps at most MAX_EVENTS", () => {
    let data: LiveData | null = start();
    data = applyLiveMessage(data, { type: "event", ts: TS, data: liveEvent("e2", TS) });
    expect(data?.events.map((event) => event.id)).toEqual(["e2", "e1"]);

    const same = applyLiveMessage(data, { type: "event", ts: TS, data: liveEvent("e2", TS) });
    expect(same).toBe(data);

    for (let index = 0; index < MAX_EVENTS + 5; index += 1) {
      data = applyLiveMessage(data, { type: "event", ts: TS, data: liveEvent(`n${index}`) });
    }
    expect(data?.events).toHaveLength(MAX_EVENTS);
    expect(data?.events[0]?.id).toBe(`n${MAX_EVENTS + 4}`);
  });

  it("keeps open calls and drops finished ones", () => {
    const data = start();

    const added = applyLiveMessage(data, { type: "call_update", ts: TS, data: call("c2") });
    const done = applyLiveMessage(added, {
      type: "call_update",
      ts: TS,
      data: call("c1", "completed"),
    });
    const unknown = applyLiveMessage(done, {
      type: "call_update",
      ts: TS,
      data: call("c9", "cancelled_rider"),
    });

    expect(Object.keys(added?.calls ?? {})).toEqual(["c1", "c2"]);
    expect(Object.keys(done?.calls ?? {})).toEqual(["c2"]);
    expect(unknown).toBe(done); // nothing changed
  });

  it("stores today's KPIs and ignores pings", () => {
    const data = start();
    expect(data.kpis).toBeNull();

    const ticked = applyLiveMessage(data, { type: "kpi_tick", ts: TS, data: kpis(12) });
    const pinged = applyLiveMessage(ticked, { type: "ping", ts: TS, data: {} });

    expect(ticked?.kpis?.calls).toBe(12);
    expect(pinged).toBe(ticked);
  });
});
