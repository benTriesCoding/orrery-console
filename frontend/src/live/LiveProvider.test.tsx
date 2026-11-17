// The live state in React: connection status, the "connection lost" banner, region switching
// and a refused connection (requirements 7.3, FR-DASH-09, FR-SHELL-04).
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../api/session";
import { applyLocale } from "../i18n";
import { problemResponse, routeFetch } from "../test/fetch";
import { FakeWebSocket, installFakeWebSocket, snapshotMessage, vehicle } from "../test/live";
import { ConnectionBanner, ConnectionIndicator } from "./ConnectionStatus";
import { useLive } from "./liveContext";
import { LiveProvider } from "./LiveProvider";

function Probe() {
  const { regionId, data } = useLive();
  return (
    <p data-testid="probe">
      {regionId}: {data ? `${Object.keys(data.vehicles).length} vehicles` : "no data"}
    </p>
  );
}

function ui(regionId: string) {
  return (
    <LiveProvider regionId={regionId}>
      <ConnectionIndicator />
      <ConnectionBanner />
      <Probe />
    </LiveProvider>
  );
}

beforeEach(() => {
  applyLocale("en");
  installFakeWebSocket();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("LiveProvider", () => {
  it("shows Live after the snapshot and the banner after 5 s without a connection", () => {
    vi.useFakeTimers();
    render(ui("region-dj"));
    expect(screen.getByText("Connecting…")).toBeInTheDocument();

    act(() => FakeWebSocket.latest().receive(snapshotMessage()));
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(screen.getByTestId("probe")).toHaveTextContent("region-dj: 2 vehicles");

    act(() => FakeWebSocket.latest().serverClose(1006));
    act(() => vi.advanceTimersByTime(4_999));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.getByRole("alert")).toHaveTextContent("Live connection lost — reconnecting…");
    expect(screen.getByText("Offline")).toBeInTheDocument();

    act(() => FakeWebSocket.latest().receive(snapshotMessage())); // a retry got through
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("Live")).toBeInTheDocument();
  });

  it("switching region closes the old connection and starts empty", () => {
    const { rerender } = render(ui("region-dj"));
    const first = FakeWebSocket.latest();
    act(() => first.receive(snapshotMessage()));

    rerender(ui("region-tb"));

    expect(first.closedWith).toBe(1000);
    expect(FakeWebSocket.latest().url).toContain("region_id=region-tb");
    expect(screen.getByTestId("probe")).toHaveTextContent("region-tb: no data");
    act(() =>
      FakeWebSocket.latest().receive(
        snapshotMessage({ region_id: "region-tb", vehicles: [vehicle("t1", "region-tb")] }),
      ),
    );
    expect(screen.getByTestId("probe")).toHaveTextContent("region-tb: 1 vehicles");
  });

  it("after a refusal it checks the session and ends it if it has expired", async () => {
    const fetchMock = routeFetch({
      "GET /api/v1/auth/me": () => problemResponse(401, "unauthenticated"),
    });
    const ended = vi.fn();
    const unsubscribe = apiSession.onUnauthenticated(ended);
    render(ui("region-dj"));

    act(() => FakeWebSocket.latest().serverClose(4403));

    expect(screen.getByRole("alert")).toHaveTextContent("Live updates are not available");
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
    await waitFor(() => expect(ended).toHaveBeenCalledOnce());
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(FakeWebSocket.instances).toHaveLength(1); // no retries
    unsubscribe();
  });
});
