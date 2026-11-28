import { readEventStream, SseParser, type SseMessage } from "./sse.ts";

function parse(chunks: string[]): SseMessage[] {
  const messages: SseMessage[] = [];
  const parser = new SseParser((message) => messages.push(message));
  for (const chunk of chunks) parser.push(chunk);
  parser.end();
  return messages;
}

describe("SseParser", () => {
  it("reads events with id, type and data, and skips keep-alive comments", () => {
    const messages = parse([
      ': keep-alive\n\n',
      'id: 1\nevent: turn_started\ndata: {"type":"turn_started"}\n\n',
      'id: 2\nevent: done\ndata: {"type":"done"}\n\n',
    ]);
    expect(messages).toEqual([
      { id: "1", event: "turn_started", data: '{"type":"turn_started"}' },
      { id: "2", event: "done", data: '{"type":"done"}' },
    ]);
  });

  it("joins events split across chunks, also inside a line and between \\r and \\n", () => {
    const messages = parse(["id: 7\r", "\nevent: rep", "ly\r\ndata: {\"a\":", "1}\r\n", "\r\n"]);
    expect(messages).toEqual([{ id: "7", event: "reply", data: '{"a":1}' }]);
  });

  it("joins several data lines with a newline and defaults the event type", () => {
    expect(parse(["data: line one\ndata:line two\n\n"])).toEqual([
      { id: null, event: "message", data: "line one\nline two" },
    ]);
  });

  it("drops an event without its closing blank line", () => {
    expect(parse(["data: complete\n\n", "data: incomplete"])).toHaveLength(1);
  });

  it("keeps the last id for the next events", () => {
    const messages = parse(["id: 3\ndata: a\n\n", "data: b\n\n"]);
    expect(messages.map((message) => message.id)).toEqual(["3", "3"]);
  });
});

describe("readEventStream", () => {
  it("decodes a byte stream, including a multi-byte character split between chunks", async () => {
    const bytes = new TextEncoder().encode('data: {"city":"Kraków"}\n\n');
    const split = bytes.indexOf(0xc3) + 1; // inside "ó"
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, split));
        controller.enqueue(bytes.slice(split));
        controller.close();
      },
    });
    const messages: SseMessage[] = [];
    await readEventStream(body, (message) => messages.push(message));
    expect(JSON.parse(messages[0]!.data)).toEqual({ city: "Kraków" });
  });
});
