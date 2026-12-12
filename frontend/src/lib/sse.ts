import { API_BASE } from "./config";
import { loadSession } from "./session";

export interface StreamEvent {
  type: string;
  data: Record<string, unknown>;
}

/** Parse a chunk of an SSE stream; returns complete events and the unconsumed remainder. */
export function parseSSE(buffer: string): { events: StreamEvent[]; rest: string } {
  const events: StreamEvent[] = [];
  const blocks = buffer.split(/\r?\n\r?\n/);
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let name = "message";
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trim());
    }
    if (name !== "message" || data.length === 0) continue;
    try {
      events.push(JSON.parse(data.join("\n")) as StreamEvent);
    } catch {
      /* ignore malformed frames */
    }
  }
  return { events, rest };
}

/**
 * Authenticated SSE over fetch (EventSource cannot send an Authorization header,
 * and tokens must not be put in URLs). Reconnects with backoff; returns a stop function.
 */
export function subscribe(onEvent: (e: StreamEvent) => void, onStatus?: (connected: boolean) => void): () => void {
  let stopped = false;
  let controller: AbortController | null = null;
  let attempt = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const connect = async () => {
    const session = loadSession();
    if (!session || stopped) return;
    controller = new AbortController();
    try {
      const res = await fetch(`${API_BASE}/stream/events`, {
        headers: { Authorization: `Bearer ${session.token}`, Accept: "text/event-stream" },
        signal: controller.signal,
      });
      if (!res.ok || !res.body) throw new Error(String(res.status));
      onStatus?.(true);
      attempt = 0;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const parsed = parseSSE(buffer + decoder.decode(value, { stream: true }));
        buffer = parsed.rest;
        parsed.events.forEach(onEvent);
      }
    } catch {
      /* fall through to reconnect */
    }
    onStatus?.(false);
    if (!stopped) {
      attempt += 1;
      timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** attempt));
    }
  };
  void connect();
  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    controller?.abort();
  };
}
