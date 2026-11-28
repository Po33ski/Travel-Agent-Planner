// Parser of text/event-stream (Server-Sent Events) for fetch() responses. EventSource cannot send the
// Authorization header, so the chat stream is read with fetch() and parsed here, following the WHATWG rules:
// lines end with \n, \r\n or \r; a blank line ends an event; lines starting with ":" are comments
// (the back end's keep-alive); "data" lines are joined with \n.

export interface SseMessage {
  id: string | null;
  event: string;
  data: string;
}

const LINE_BREAK = /\r\n|\r|\n/;

export class SseParser {
  private buffer = "";
  private data: string[] = [];
  private event = "";
  private id: string | null = null;
  private afterCarriageReturn = false;
  private readonly onMessage: (message: SseMessage) => void;

  constructor(onMessage: (message: SseMessage) => void) {
    this.onMessage = onMessage;
  }

  push(chunk: string): void {
    // A "\r\n" split between two chunks: the "\r" already ended the line, so the "\n" is not a blank line
    if (this.afterCarriageReturn && chunk.startsWith("\n")) chunk = chunk.slice(1);
    this.afterCarriageReturn = chunk.endsWith("\r");
    this.buffer += chunk;
    const lines = this.buffer.split(LINE_BREAK);
    // The last part has no line break yet (or is "")
    this.buffer = lines.pop() ?? "";
    for (const line of lines) this.processLine(line);
  }

  /** The stream ended: an event without its closing blank line is dropped, as the specification says. */
  end(): void {
    this.buffer = "";
    this.reset();
  }

  private processLine(line: string): void {
    if (line === "") {
      this.dispatch();
      return;
    }
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    switch (field) {
      case "data":
        this.data.push(value);
        break;
      case "event":
        this.event = value;
        break;
      case "id":
        if (!value.includes("\0")) this.id = value;
        break;
      default:
        // "retry" and unknown fields are ignored
        break;
    }
  }

  private dispatch(): void {
    if (this.data.length > 0) {
      this.onMessage({ id: this.id, event: this.event || "message", data: this.data.join("\n") });
    }
    this.reset();
  }

  private reset(): void {
    this.data = [];
    this.event = "";
  }
}

/** Read a response body as Server-Sent Events until it ends or the signal aborts. */
export async function readEventStream(
  body: ReadableStream<Uint8Array>,
  onMessage: (message: SseMessage) => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser(onMessage);
  const abort = () => void reader.cancel().catch(() => undefined);
  signal?.addEventListener("abort", abort, { once: true });
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.push(decoder.decode(value, { stream: true }));
    }
    parser.push(decoder.decode());
    parser.end();
  } finally {
    signal?.removeEventListener("abort", abort);
    reader.releaseLock();
  }
}
