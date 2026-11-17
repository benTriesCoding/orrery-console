// The live WebSocket client: pong, backoff, "lost" after 5 s, refusal, silence (requirements 7.3).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LiveMessage } from "../api/types";
import { FakeWebSocket, installFakeWebSocket, snapshotMessage } from "../test/live";
import {
  backoffDelay,
  type ConnectionState,
  LiveConnection,
  liveSocketUrl,
  LOST_AFTER_MS,
  SILENCE_LIMIT_MS,
} from "./connection";

function connect(regionId = "region-dj") {
  const messages: LiveMessage[] = [];
  const states: ConnectionState[] = [];
  const onRefused = vi.fn();
  const connection = new LiveConnection({
    regionId,
    onMessage: (message) => messages.push(message),
    onState: (state) => states.push(state),
    onRefused,
  });
  connection.start();
  const last = () => states.at(-1) ?? { status: "connecting", lost: false };
  return { connection, messages, states, onRefused, last };
}

beforeEach(() => {
  vi.useFakeTimers();
  installFakeWebSocket();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("liveSocketUrl and backoffDelay", () => {
  it("uses the page's own host, wss on https, and the region", () => {
    expect(liveSocketUrl("r 1", { protocol: "http:", host: "localhost:5173" })).toBe(
      "ws://localhost:5173/api/v1/live/ws?region_id=r%201",
    );
    expect(liveSocketUrl("r1", { protocol: "https:", host: "console.example" })).toBe(
      "wss://console.example/api/v1/live/ws?region_id=r1",
    );
  });

  it("doubles from 1 s up to 30 s", () => {
    expect([0, 1, 2, 3, 4, 5, 6].map(backoffDelay)).toEqual([
      1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000,
    ]);
  });
});

describe("LiveConnection", () => {
  it("goes live on the snapshot, passes messages on and answers pings", () => {
    const live = connect();
    const socket = FakeWebSocket.latest();
    expect(socket.url).toContain("/api/v1/live/ws?region_id=region-dj");

    socket.receive(snapshotMessage());
    socket.receive({ type: "ping", ts: "2026-10-05T00:00:20Z", data: {} });

    expect(live.last()).toEqual({ status: "live", lost: false });
    expect(live.messages.map((message) => message.type)).toEqual(["snapshot", "ping"]);
    expect(socket.sent).toEqual([JSON.stringify({ type: "pong" })]);
  });

  it("reconnects with backoff, shows lost after 5 s and recovers on the next snapshot", () => {
    const live = connect();
    FakeWebSocket.latest().receive(snapshotMessage());

    FakeWebSocket.latest().serverClose(1006); // backend stopped
    expect(live.last()).toEqual({ status: "reconnecting", lost: false });
    vi.advanceTimersByTime(1_000); // first retry after 1 s
    expect(FakeWebSocket.instances).toHaveLength(2);
    FakeWebSocket.latest().serverClose(1006);
    vi.advanceTimersByTime(1_999);
    expect(FakeWebSocket.instances).toHaveLength(2); // the second retry waits 2 s
    vi.advanceTimersByTime(1);
    expect(FakeWebSocket.instances).toHaveLength(3);

    vi.advanceTimersByTime(LOST_AFTER_MS - 3_000); // 5 s without a working connection
    expect(live.last()).toEqual({ status: "reconnecting", lost: true });

    FakeWebSocket.latest().receive(snapshotMessage()); // backend back
    expect(live.last()).toEqual({ status: "live", lost: false });
    FakeWebSocket.latest().serverClose(1006);
    vi.advanceTimersByTime(1_000); // the delay starts again at 1 s
    expect(FakeWebSocket.instances).toHaveLength(4);
  });

  it("shows lost when the first connection cannot be made", () => {
    const live = connect();
    FakeWebSocket.latest().serverClose(1006);

    vi.advanceTimersByTime(LOST_AFTER_MS);

    expect(live.last().lost).toBe(true);
  });

  it("stops for good when the server refuses (4403)", () => {
    const live = connect();
    FakeWebSocket.latest().serverClose(4403);

    vi.advanceTimersByTime(60_000);

    expect(live.last()).toEqual({ status: "refused", lost: false });
    expect(live.onRefused).toHaveBeenCalledOnce();
    expect(FakeWebSocket.instances).toHaveLength(1);
  });

  it("replaces a connection that stays silent", () => {
    connect();
    const first = FakeWebSocket.latest();
    first.receive(snapshotMessage());

    vi.advanceTimersByTime(SILENCE_LIMIT_MS);
    expect(first.closedWith).toBe(1000);
    vi.advanceTimersByTime(1_000);

    expect(FakeWebSocket.instances).toHaveLength(2);
  });

  it("closes the socket on stop and reports nothing afterwards", () => {
    const live = connect();
    const socket = FakeWebSocket.latest();
    socket.receive(snapshotMessage());
    const reported = live.states.length;

    live.connection.stop();
    socket.serverClose(1006);
    vi.advanceTimersByTime(60_000);

    expect(socket.closedWith).toBe(1000);
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(live.states).toHaveLength(reported);
  });
});
