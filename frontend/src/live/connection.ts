// The live WebSocket for one region (requirements 7.3, FR-DASH-09), without any React:
// - connects to /api/v1/live/ws?region_id=... on the page's own host (the dev server and
//   nginx forward it to the backend, D-006); the browser sends the session cookie;
// - answers every ping with {"type": "pong"};
// - after the connection drops, retries with exponential backoff: 1 s, 2 s, 4 s ... 30 s;
//   the delay starts again at 1 s once a snapshot has arrived;
// - "lost" becomes true when there has been no working connection for LOST_AFTER_MS
//   (the "Live connection lost - reconnecting" banner) and false again with the next
//   snapshot;
// - a connection that stays silent for SILENCE_LIMIT_MS (two missed pings) is treated as
//   dead and replaced;
// - close code 4403 (not logged in, no permission, region out of scope) is final: no
//   retries, status "refused".
import type { LiveMessage } from "../api/types";

export const BACKOFF_MIN_MS = 1_000;
export const BACKOFF_MAX_MS = 30_000;
export const LOST_AFTER_MS = 5_000;
export const SILENCE_LIMIT_MS = 45_000; // the server pings every 20 s
export const CLOSE_REFUSED = 4403;

export type ConnectionStatus = "connecting" | "live" | "reconnecting" | "refused";

export interface ConnectionState {
  status: ConnectionStatus;
  /** True once there has been no working connection for LOST_AFTER_MS. */
  lost: boolean;
}

export interface LiveConnectionOptions {
  regionId: string;
  onMessage: (message: LiveMessage) => void;
  onState: (state: ConnectionState) => void;
  /** Called once when the server refuses the connection (close code 4403). */
  onRefused?: () => void;
  /** Opens the socket; tests pass a fake. Looked up when called, like the API's fetch. */
  createSocket?: (url: string) => WebSocket;
  /** Where the page is served from (tests pass their own). */
  location?: Pick<Location, "protocol" | "host">;
}

/** Wait before reconnect attempt number `attempt` (0-based): 1 s, 2 s, 4 s ... at most 30 s. */
export function backoffDelay(attempt: number): number {
  return Math.min(BACKOFF_MAX_MS, BACKOFF_MIN_MS * 2 ** attempt);
}

export function liveSocketUrl(
  regionId: string,
  location: Pick<Location, "protocol" | "host"> = window.location,
): string {
  const scheme = location.protocol === "https:" ? "wss:" : "ws:";
  return `${scheme}//${location.host}/api/v1/live/ws?region_id=${encodeURIComponent(regionId)}`;
}

function isLiveMessage(value: unknown): value is LiveMessage {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as { type?: unknown }).type === "string" &&
    "data" in value
  );
}

export class LiveConnection {
  private readonly options: LiveConnectionOptions;
  private socket: WebSocket | null = null;
  private attempt = 0;
  private state: ConnectionState = { status: "connecting", lost: false };
  private stopped = false;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private lostTimer: ReturnType<typeof setTimeout> | null = null;
  private silenceTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(options: LiveConnectionOptions) {
    this.options = options;
  }

  start(): void {
    this.armLostTimer();
    this.connect();
  }

  /** Close for good. A stopped connection reports nothing more. */
  stop(): void {
    this.stopped = true;
    this.clearTimers();
    this.dropSocket();
  }

  private connect(): void {
    const url = liveSocketUrl(this.options.regionId, this.options.location);
    const create = this.options.createSocket ?? ((target: string) => new WebSocket(target));
    const socket = create(url);
    this.socket = socket;
    socket.onmessage = (event: MessageEvent) => this.handleMessage(event);
    socket.onclose = (event: CloseEvent) => this.handleClose(event.code);
    this.armSilenceTimer();
  }

  private handleMessage(event: MessageEvent): void {
    let message: unknown;
    try {
      message = JSON.parse(String(event.data));
    } catch {
      return; // not JSON: ignore
    }
    if (!isLiveMessage(message)) {
      return;
    }
    this.armSilenceTimer();
    if (message.type === "ping") {
      this.socket?.send(JSON.stringify({ type: "pong" }));
    }
    if (message.type === "snapshot") {
      this.attempt = 0;
      this.clearLostTimer();
      this.setState({ status: "live", lost: false });
    }
    this.options.onMessage(message);
  }

  private handleClose(code: number): void {
    this.dropSocket();
    if (this.stopped) {
      return;
    }
    if (code === CLOSE_REFUSED) {
      this.clearTimers();
      this.setState({ status: "refused", lost: false });
      this.options.onRefused?.();
      return;
    }
    if (this.state.status === "live") {
      this.armLostTimer();
    }
    this.setState({ status: "reconnecting", lost: this.state.lost });
    const delay = backoffDelay(this.attempt);
    this.attempt += 1;
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delay);
  }

  private armSilenceTimer(): void {
    if (this.silenceTimer !== null) {
      clearTimeout(this.silenceTimer);
    }
    this.silenceTimer = setTimeout(() => {
      this.silenceTimer = null;
      this.handleClose(1006); // closes the silent socket, then retries as after any drop
    }, SILENCE_LIMIT_MS);
  }

  private armLostTimer(): void {
    this.clearLostTimer();
    this.lostTimer = setTimeout(() => {
      this.lostTimer = null;
      this.setState({ ...this.state, lost: true });
    }, LOST_AFTER_MS);
  }

  private clearLostTimer(): void {
    if (this.lostTimer !== null) {
      clearTimeout(this.lostTimer);
      this.lostTimer = null;
    }
  }

  private clearTimers(): void {
    this.clearLostTimer();
    for (const timer of [this.retryTimer, this.silenceTimer]) {
      if (timer !== null) {
        clearTimeout(timer);
      }
    }
    this.retryTimer = null;
    this.silenceTimer = null;
  }

  /** Forget the current socket: no more events from it, and close it if it is still open. */
  private dropSocket(): void {
    const socket = this.socket;
    this.socket = null;
    if (this.silenceTimer !== null) {
      clearTimeout(this.silenceTimer);
      this.silenceTimer = null;
    }
    if (socket) {
      socket.onmessage = null;
      socket.onclose = null;
      if (socket.readyState <= 1) {
        socket.close(1000); // still connecting (0) or open (1)
      }
    }
  }

  private setState(state: ConnectionState): void {
    if (this.stopped || (state.status === this.state.status && state.lost === this.state.lost)) {
      return;
    }
    this.state = state;
    this.options.onState(state);
  }
}
