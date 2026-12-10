import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { openStatusSocket } from "@/lib/api/status-socket";
import { setAccessTokenGetter } from "@/lib/api/client";
import { watchTransferStatus } from "@/features/transfers/api/watch-transfer-status";

class FakeSocket {
  static instances: FakeSocket[] = [];
  static OPEN = 1;
  static CONNECTING = 0;
  readyState = 0;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  close() {
    this.closed = true;
  }
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

function ticketResponse(status = 200) {
  return vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response(JSON.stringify({ ticket: "t-123" }), { status }));
}

describe("openStatusSocket", () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    setAccessTokenGetter(async () => "token-123");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setAccessTokenGetter(null);
  });

  it("asks for a one-time ticket with the bearer token, then opens the socket with it", async () => {
    const fetchSpy = ticketResponse();

    openStatusSocket("transfer", "r 1", { onMessage: vi.fn(), onClose: vi.fn() });
    await flush();

    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toMatch(/\/ws-tickets$/);
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ domain: "transfer", request_id: "r 1" });
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer token-123");
    expect(FakeSocket.instances).toHaveLength(1);
    expect(FakeSocket.instances[0]!.url).toMatch(/\/ws\/transfer\/r%201\?ticket=t-123$/);
  });

  it("reports a close, and opens nothing, when no ticket is granted", async () => {
    ticketResponse(404);
    const onClose = vi.fn();

    openStatusSocket("payment", "r-1", { onMessage: vi.fn(), onClose });
    await flush();

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it("never opens a socket once disposed, even if the ticket arrives later", async () => {
    ticketResponse();
    const onClose = vi.fn();

    const dispose = openStatusSocket("purchase", "r-1", { onMessage: vi.fn(), onClose });
    dispose();
    await flush();

    expect(FakeSocket.instances).toHaveLength(0);
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("watchTransferStatus over a ticketed socket", () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    vi.stubGlobal("WebSocket", FakeSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("delivers the verdict the socket sends", async () => {
    ticketResponse();
    const onStatus = vi.fn();

    watchTransferStatus("r-1", { onStatus, onUnavailable: vi.fn() });
    await flush();
    FakeSocket.instances[0]!.onmessage?.({ data: JSON.stringify({ request_id: "r-1", status: "approved" }) });

    expect(onStatus).toHaveBeenCalledWith(expect.objectContaining({ status: "approved" }));
  });

  it("reports unavailable when the ticket is refused", async () => {
    ticketResponse(404);
    const onUnavailable = vi.fn();

    watchTransferStatus("r-1", { onStatus: vi.fn(), onUnavailable });
    await flush();

    expect(onUnavailable).toHaveBeenCalledTimes(1);
  });
});
