import { clientError, errorFromResponse, isAbortError, toApiError } from "./errors.ts";
import { readEventStream } from "./sse.ts";
import type { StreamEvent, StreamEventType } from "./types.ts";

/** Headers that authenticate a request: a bearer token, or X-Dev-User with the back end's dev bypass. */
export type AuthHeaders = (options: { forceRefresh: boolean }) => Promise<Record<string, string>>;

type Method = "GET" | "POST" | "DELETE";

interface RequestOptions {
  /** Sent as JSON */
  body?: unknown;
  /** Sent as it is, with its own type as Content-Type (a recording for dictation) */
  rawBody?: Blob;
  query?: Record<string, string | number | boolean>;
  signal?: AbortSignal;
  /** false for the public endpoints (/auth/config) */
  auth?: boolean;
}

interface StreamOptions extends RequestOptions {
  /** Called for every event; `id` is the event's sequence number, used to resume the stream. */
  onEvent: (event: StreamEvent, id: number | null) => void;
}

const STREAM_EVENT_TYPES = new Set<StreamEventType>([
  "turn_started",
  "status",
  "question",
  "question_closed",
  "panel",
  "reply",
  "error",
  "done",
]);

function isStreamEvent(value: unknown): value is StreamEvent {
  return (
    typeof value === "object" &&
    value !== null &&
    STREAM_EVENT_TYPES.has((value as { type?: unknown }).type as StreamEventType)
  );
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly authHeaders: AuthHeaders;

  /**
   * @param baseUrl  "" in development (Vite proxies /api to the back end) and when nginx serves both under one
   *                 origin; otherwise the back end's URL (VITE_API_BASE_URL).
   */
  constructor(baseUrl: string, authHeaders: AuthHeaders) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.authHeaders = authHeaders;
  }

  async request<T>(method: Method, path: string, options: RequestOptions = {}): Promise<T> {
    const response = await this.send(method, path, options, "application/json");
    if (response.status === 204) return undefined as T;
    try {
      return (await response.json()) as T;
    } catch {
      throw clientError("UNKNOWN_ERROR", "The server sent an answer that cannot be read.", response.status);
    }
  }

  /** Send a request whose answer is a chat stream; resolves when the stream ends. */
  async stream(method: Method, path: string, options: StreamOptions): Promise<void> {
    const response = await this.send(method, path, options, "text/event-stream");
    if (!response.body) throw clientError("STREAM_INTERRUPTED", "The answer has no body.", response.status);
    await readEventStream(
      response.body,
      (message) => {
        let data: unknown;
        try {
          data = JSON.parse(message.data);
        } catch {
          return; // not an event of ours
        }
        if (!isStreamEvent(data)) return;
        const id = message.id === null ? null : Number(message.id);
        options.onEvent(data, Number.isFinite(id) ? id : null);
      },
      options.signal,
    );
  }

  private url(path: string, query?: RequestOptions["query"]): string {
    const search = query
      ? `?${new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)])).toString()}`
      : "";
    return `${this.baseUrl}${path}${search}`;
  }

  private async send(method: Method, path: string, options: RequestOptions, accept: string): Promise<Response> {
    const url = this.url(path, options.query);
    const attempt = async (forceRefresh: boolean): Promise<Response> => {
      const headers: Record<string, string> = { Accept: accept };
      let body: BodyInit | undefined;
      if (options.rawBody !== undefined) {
        headers["Content-Type"] = options.rawBody.type || "application/octet-stream";
        body = options.rawBody;
      } else if (options.body !== undefined) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(options.body);
      }
      if (options.auth !== false) Object.assign(headers, await this.authHeaders({ forceRefresh }));
      try {
        return await fetch(url, {
          method,
          headers,
          body,
          signal: options.signal,
          cache: "no-store",
        });
      } catch (error) {
        if (isAbortError(error)) throw error;
        throw toApiError(error);
      }
    };

    let response = await attempt(false);
    // An expired token: get a new one once and try again
    if (response.status === 401 && options.auth !== false) {
      const error = await errorFromResponse(response.clone());
      if (error.code === "AUTH_TOKEN_EXPIRED") response = await attempt(true);
    }
    if (!response.ok) throw await errorFromResponse(response);
    return response;
  }
}
