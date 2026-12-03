/**
 * Server-Sent Events over fetch. The agent endpoints that start or resume a run are POSTs,
 * which `EventSource` cannot send, so the stream is read and parsed here.
 */
import { rawFetch, toApiError, type RequestOptions } from "./client";

export type SseEvent = { event: string; data: Record<string, unknown> };

/** Incremental parser: feed text chunks, get complete events back. */
export class SseParser {
  private buffer = "";

  push(chunk: string): SseEvent[] {
    this.buffer += chunk.replace(/\r\n/g, "\n");
    const events: SseEvent[] = [];
    let boundary = this.buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = this.buffer.slice(0, boundary);
      this.buffer = this.buffer.slice(boundary + 2);
      const parsed = parseBlock(block);
      if (parsed) events.push(parsed);
      boundary = this.buffer.indexOf("\n\n");
    }
    return events;
  }
}

function parseBlock(block: string): SseEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (data.length === 0) return null;
  try {
    return { event, data: JSON.parse(data.join("\n")) as Record<string, unknown> };
  } catch {
    return null;
  }
}

/** Open a stream and call `onEvent` for each event until the server closes it. */
export async function streamEvents(
  path: string,
  onEvent: (event: SseEvent) => void,
  options: RequestOptions = {},
): Promise<void> {
  const response = await rawFetch(path, {
    ...options,
    headers: { Accept: "text/event-stream", ...options.headers },
  });
  if (!response.ok) throw await toApiError(response);
  if (!response.body) return;
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (const event of parser.push(value)) onEvent(event);
  }
}
