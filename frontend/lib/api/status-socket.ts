import { ApiError, authorizedFetch, describeFailure, gatewayOrigin, toWebSocketUrl } from "./client";

export type StatusDomain = "transfer" | "payment" | "purchase";

const SOCKET_PATH: Record<StatusDomain, string> = {
  transfer: "/ws/transfer",
  payment: "/ws/payments",
  purchase: "/ws/purchases",
};

interface SocketHandlers {
  onMessage: (data: unknown) => void;
  /** The socket closed — or never opened because no ticket was granted. */
  onClose: () => void;
}

async function requestTicket(domain: StatusDomain, requestId: string): Promise<string> {
  const response = await authorizedFetch(`${gatewayOrigin()}/ws-tickets`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ domain, request_id: requestId }),
  });
  if (!response.ok) {
    throw new ApiError(await describeFailure(response), response.status);
  }
  return ((await response.json()) as { ticket: string }).ticket;
}

/**
 * Opens the status websocket of one request. A browser cannot send the bearer
 * token on a websocket, and a long-lived token must not travel in a URL, so
 * this first trades it for a one-time ticket (`POST /ws-tickets`, valid ~30s,
 * bound to this request) and opens the socket with that. Returns a cleanup.
 */
export function openStatusSocket(domain: StatusDomain, requestId: string, handlers: SocketHandlers): () => void {
  let socket: WebSocket | null = null;
  let disposed = false;

  requestTicket(domain, requestId)
    .then((ticket) => {
      if (disposed) return;
      const path = `${SOCKET_PATH[domain]}/${encodeURIComponent(requestId)}?ticket=${encodeURIComponent(ticket)}`;
      socket = new WebSocket(toWebSocketUrl(gatewayOrigin(), path));
      socket.onmessage = (event) => handlers.onMessage(event.data);
      socket.onclose = () => handlers.onClose();
      // An error is always followed by a close, so let onclose do the reporting.
      socket.onerror = () => {};
    })
    .catch(() => {
      if (!disposed) handlers.onClose();
    });

  return () => {
    disposed = true;
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
      socket.close();
    }
  };
}
