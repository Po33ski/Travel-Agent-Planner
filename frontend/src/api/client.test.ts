import { ApiClient } from "./client.ts";
import { ApiError, parseErrorBody, toApiError } from "./errors.ts";
import type { StreamEvent } from "./types.ts";

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const errorBody = (code: string, message = "msg") => ({ error: { code, message, request_id: "req-1", details: null } });

describe("ApiClient.request", () => {
  it("sends the auth headers and JSON, and returns the parsed body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    const client = new ApiClient("http://api/", async () => ({ "X-Dev-User": "ola" }));

    await expect(client.request("POST", "/api/v1/x", { body: { a: 1 } })).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("http://api/api/v1/x");
    expect(init.headers).toMatchObject({ "X-Dev-User": "ola", "Content-Type": "application/json" });
    expect(init.body).toBe('{"a":1}');
  });

  it("sends a recording as it is, with its own type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { text: "Hello" }));
    vi.stubGlobal("fetch", fetchMock);
    const client = new ApiClient("", async () => ({ Authorization: "Bearer t" }));
    const wav = new Blob(["RIFF"], { type: "audio/wav" });

    await client.request("POST", "/api/v1/speech/transcriptions", { rawBody: wav, query: { language: "pl-PL" } });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/speech/transcriptions?language=pl-PL");
    expect(init.headers).toMatchObject({ Authorization: "Bearer t", "Content-Type": "audio/wav" });
    expect(init.body).toBe(wav);
  });

  it("turns an error response into an ApiError with the back end's code and request id", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(409, errorBody("CONVERSATION_BUSY"))));
    const client = new ApiClient("", async () => ({}));
    const error = await client.request("GET", "/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("CONVERSATION_BUSY");
    expect((error as ApiError).body.request_id).toBe("req-1");
    expect((error as ApiError).status).toBe(409);
  });

  it("gets a new token once when the token expired", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(401, errorBody("AUTH_TOKEN_EXPIRED")))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    const headers = vi.fn(async ({ forceRefresh }: { forceRefresh: boolean }) => ({
      Authorization: forceRefresh ? "Bearer new" : "Bearer old",
    }));
    const client = new ApiClient("", headers);

    await expect(client.request("GET", "/x")).resolves.toEqual({ ok: true });
    expect(headers).toHaveBeenLastCalledWith({ forceRefresh: true });
    expect(fetchMock.mock.calls[1]![1].headers.Authorization).toBe("Bearer new");
  });

  it("does not send auth headers to public endpoints", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, {}));
    vi.stubGlobal("fetch", fetchMock);
    const headers = vi.fn(async () => ({ Authorization: "Bearer x" }));
    await new ApiClient("", headers).request("GET", "/api/v1/auth/config", { auth: false });
    expect(headers).not.toHaveBeenCalled();
  });

  it("reports an unreachable server as NETWORK_ERROR and a non-JSON 502 as SERVICE_UNAVAILABLE", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const client = new ApiClient("", async () => ({}));
    expect(((await client.request("GET", "/x").catch((e: unknown) => e)) as ApiError).code).toBe("NETWORK_ERROR");

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>Bad gateway</html>", { status: 502 })));
    expect(((await client.request("GET", "/x").catch((e: unknown) => e)) as ApiError).code).toBe("SERVICE_UNAVAILABLE");
  });
});

describe("ApiClient.stream", () => {
  it("delivers the typed events with their sequence numbers and ignores unknown ones", async () => {
    const body =
      'id: 1\nevent: turn_started\ndata: {"type":"turn_started","conversation_id":"c","turn_id":"t"}\n\n' +
      'id: 2\nevent: strange\ndata: {"type":"strange"}\n\n' +
      ": keep-alive\n\n" +
      'id: 3\nevent: done\ndata: {"type":"done","turn_id":"t","status":"completed"}\n\n';
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } })),
    );
    const events: [StreamEvent["type"], number | null][] = [];
    await new ApiClient("", async () => ({})).stream("POST", "/s", {
      onEvent: (event, id) => events.push([event.type, id]),
    });
    expect(events).toEqual([
      ["turn_started", 1],
      ["done", 3],
    ]);
  });
});

describe("error helpers", () => {
  it("maps an unknown error code to UNKNOWN_ERROR and keeps the message", () => {
    expect(parseErrorBody(errorBody("SOMETHING_NEW", "From a newer back end"))).toMatchObject({
      code: "UNKNOWN_ERROR",
      message: "From a newer back end",
    });
  });

  it("returns null for something that is not an error body", () => {
    expect(parseErrorBody({ detail: "x" })).toBeNull();
    expect(parseErrorBody("text")).toBeNull();
  });

  it("wraps any thrown value", () => {
    expect(toApiError(new Error("boom")).code).toBe("UNKNOWN_ERROR");
  });
});
