import {
  BACKEND_ERROR_CODES,
  type ClientErrorCode,
  type ErrorBody,
  type ErrorCode,
  type ErrorDetail,
} from "./types.ts";

const KNOWN_CODES = new Set<string>(BACKEND_ERROR_CODES);

/** An error the API reported (or that the front end could not get an answer for), in the back end's shape. */
export class ApiError extends Error {
  readonly body: ErrorBody;
  readonly status: number;

  constructor(body: ErrorBody, status: number) {
    super(body.message);
    this.name = "ApiError";
    this.body = body;
    this.status = status;
  }

  get code(): ErrorCode {
    return this.body.code;
  }
}

export function clientError(code: ClientErrorCode, message: string, status = 0): ApiError {
  return new ApiError({ code, message, request_id: null, details: null }, status);
}

function isErrorDetail(value: unknown): value is ErrorDetail {
  return typeof value === "object" && value !== null && typeof (value as ErrorDetail).message === "string";
}

/** Read the ErrorBody of an error response or an "error" stream event; null when it is not one. */
export function parseErrorBody(value: unknown): ErrorBody | null {
  if (typeof value !== "object" || value === null) return null;
  const candidate = (value as { error?: unknown }).error ?? value;
  if (typeof candidate !== "object" || candidate === null) return null;
  const { code, message, request_id, details } = candidate as Record<string, unknown>;
  if (typeof code !== "string" || typeof message !== "string") return null;
  return {
    // An unknown code (a newer back end) is shown with the back end's English message
    code: (KNOWN_CODES.has(code) ? code : "UNKNOWN_ERROR") as ErrorCode,
    message,
    request_id: typeof request_id === "string" ? request_id : null,
    details: Array.isArray(details) ? details.filter(isErrorDetail) : null,
  };
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let body: ErrorBody | null = null;
  try {
    body = parseErrorBody(await response.json());
  } catch {
    // Not JSON: a proxy error page, for example
  }
  body ??= {
    code: response.status >= 500 ? "SERVICE_UNAVAILABLE" : "HTTP_ERROR",
    message: `HTTP ${response.status}`,
    request_id: response.headers.get("X-Request-ID"),
    details: null,
  };
  return new ApiError(body, response.status);
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/** Any thrown value as an ApiError, so every error is shown the same way. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  // fetch() rejects with a TypeError when the server cannot be reached
  if (error instanceof TypeError) return clientError("NETWORK_ERROR", "The server cannot be reached.");
  return clientError("UNKNOWN_ERROR", error instanceof Error ? error.message : "Unexpected error.");
}
