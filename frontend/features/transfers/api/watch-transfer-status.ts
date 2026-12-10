import { openStatusSocket } from "@/lib/api/status-socket";
import { parseTransferStatus } from "./parse-transfer-status";
import type { TransferStatus } from "../types";

interface StatusWatcher {
  onStatus: (status: TransferStatus) => void;
  /** The socket closed without ever delivering a verdict. */
  onUnavailable: () => void;
}

/**
 * Watches one transfer over a native WebSocket (spec §7).
 *
 * The gateway sends a single message and closes, so a close is only a problem
 * when nothing arrived first. Returns a cleanup function.
 */
export function watchTransferStatus(requestId: string, watcher: StatusWatcher): () => void {
  let delivered = false;
  let disposed = false;

  const close = openStatusSocket("transfer", requestId, {
    onMessage: (data) => {
      const parsed = safeParse(data);
      const status = parsed === undefined ? null : parseTransferStatus(parsed);
      if (status === null) return;
      delivered = true;
      if (!disposed) watcher.onStatus(status);
    },
    onClose: () => {
      if (!delivered && !disposed) watcher.onUnavailable();
    },
  });

  return () => {
    disposed = true;
    close();
  };
}

function safeParse(data: unknown): unknown {
  if (typeof data !== "string") return undefined;
  try {
    return JSON.parse(data);
  } catch {
    return undefined;
  }
}
