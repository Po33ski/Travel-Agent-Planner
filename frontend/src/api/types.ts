// Types of the back end's API (backend/app/schemas/*). Keep them in sync with the Pydantic models; the OpenAPI
// document of the back end (/openapi.json, development only) holds the same shapes, the stream events as
// "StreamEvent".

// ------------------------------------------------------------------ errors (backend/app/core/errors.py)

export const BACKEND_ERROR_CODES = [
  "VALIDATION_ERROR",
  "NOT_FOUND",
  "METHOD_NOT_ALLOWED",
  "RATE_LIMITED",
  "CONFIRMATION_REQUIRED",
  "HTTP_ERROR",
  "AUTH_REQUIRED",
  "AUTH_INVALID_TOKEN",
  "AUTH_TOKEN_EXPIRED",
  "AUTH_INSUFFICIENT_SCOPE",
  "AUTH_FORBIDDEN",
  "AUTH_NOT_CONFIGURED",
  "AUTH_PROVIDER_UNAVAILABLE",
  "CONVERSATION_NOT_FOUND",
  "CONVERSATION_BUSY",
  "CONVERSATION_LIMIT",
  "TURN_NOT_FOUND",
  "TURN_CANCELLED",
  "QUESTION_NOT_FOUND",
  "CONTENT_FILTERED",
  "AGENT_REPLY_BLOCKED",
  "AGENT_EMPTY_REPLY",
  "AGENT_INVALID_REPLY",
  "AGENT_TIMEOUT",
  "AGENT_FAILED",
  "PROPOSAL_NOT_FOUND",
  "TRIP_NOT_FOUND",
  "MEMORY_UNAVAILABLE",
  "SPEECH_NOT_CONFIGURED",
  "SPEECH_AUDIO_INVALID",
  "SPEECH_AUDIO_TOO_LONG",
  "SPEECH_NO_MATCH",
  "SPEECH_BUSY",
  "SPEECH_UNAVAILABLE",
  "SERVICE_UNAVAILABLE",
  "INTERNAL_ERROR",
] as const;

// Codes the front end itself produces (no response from the back end, or one it cannot read)
export const CLIENT_ERROR_CODES = [
  "NETWORK_ERROR",
  "STREAM_INTERRUPTED",
  "SIGN_IN_FAILED",
  // Dictation: the browser refused the microphone, has none, or could not record or read the recording
  "MICROPHONE_DENIED",
  "MICROPHONE_NOT_FOUND",
  "RECORDING_FAILED",
  "UNKNOWN_ERROR",
] as const;

export type BackendErrorCode = (typeof BACKEND_ERROR_CODES)[number];
export type ClientErrorCode = (typeof CLIENT_ERROR_CODES)[number];
export type ErrorCode = BackendErrorCode | ClientErrorCode;

export interface ErrorDetail {
  field: string | null;
  message: string;
  type: string | null;
}

export interface ErrorBody {
  code: ErrorCode;
  message: string;
  request_id: string | null;
  details: ErrorDetail[] | null;
}

export interface ErrorResponse {
  error: ErrorBody;
}

// ------------------------------------------------------------------ sign-in (backend/app/schemas/auth.py)

export interface AuthConfig {
  enabled: boolean;
  dev_bypass: boolean;
  authority: string;
  tenant_id: string;
  known_authorities: string[];
  spa_client_id: string | null;
  api_scopes: string[];
}

export interface UserInfo {
  user_id: string;
  name: string | null;
  username: string | null;
  roles: string[];
}

export interface SessionResponse {
  user: UserInfo;
  is_new_user: boolean;
  profile_created_at: string | null;
}

// ------------------------------------------------------------------ panels (backend/app/schemas/panels.py)

export interface WeatherDay {
  date: string;
  temp_max: number | null;
  temp_min: number | null;
  feels_like: number | null;
  precip_mm: number | null;
  precip_probability: number | null;
  precip_types: string[];
  wind_speed_kmh: number | null;
  conditions: string | null;
  description: string | null;
  sunrise: string | null;
  sunset: string | null;
}

export interface WeatherPanel {
  id: string;
  kind: "weather";
  location: string;
  resolved_address: string | null;
  timezone: string | null;
  days: WeatherDay[];
}

export interface HotelReview {
  rating: number | null;
  text: string;
}

export interface Hotel {
  name: string;
  type: string | null;
  address: string | null;
  rating: number | null;
  reviews_count: number | null;
  price_level: string | null;
  summary: string | null;
  reviews: HotelReview[];
  allows_dogs: boolean | null;
  good_for_children: boolean | null;
  parking: string[];
  website: string | null;
  google_maps_url: string | null;
  recommended: boolean;
}

export interface HotelsPanel {
  id: string;
  kind: "hotels";
  city: string;
  preferences: string | null;
  note: string | null;
  hotels: Hotel[];
}

export type Panel = WeatherPanel | HotelsPanel;

// ------------------------------------------------------------------ chat (backend/app/schemas/chat.py)

export type Specialist = "guide" | "web" | "weather" | "hotel";
export type ReplyKind = "answer" | "out_of_scope";
export type StatusStage = "scope_check" | "thinking" | "specialist_started" | "specialist_finished";
export type QuestionCloseReason = "answered" | "skipped" | "expired" | "cancelled";
export type TurnStatus = "completed" | "failed" | "cancelled";

export interface PendingQuestion {
  question_id: string;
  specialist: Specialist;
  question: string;
  expires_at: string;
}

export interface ConversationCreatedResponse {
  conversation_id: string;
  created_at: string;
  memory_loaded: boolean;
}

export interface ConversationStatusResponse {
  conversation_id: string;
  created_at: string;
  last_activity_at: string;
  turns: number;
  busy: boolean;
  current_turn_id: string | null;
  pending_questions: PendingQuestion[];
}

export interface EndConversationResponse {
  conversation_id: string;
  turns: number;
  saved_for_fine_tuning: boolean;
  memory_extraction_failed: boolean;
  proposal: MemoryProposal | null;
}

export type StreamEvent =
  | { type: "turn_started"; conversation_id: string; turn_id: string }
  | { type: "status"; stage: StatusStage; specialist: Specialist | null }
  | ({ type: "question" } & PendingQuestion)
  | { type: "question_closed"; question_id: string; reason: QuestionCloseReason }
  | { type: "panel"; panel: Panel }
  | { type: "reply"; turn_id: string; kind: ReplyKind; text: string; panels: Panel[]; warnings: string[] }
  | { type: "error"; error: ErrorBody }
  | { type: "done"; turn_id: string; status: TurnStatus };

export type StreamEventType = StreamEvent["type"];

// ------------------------------------------------------------------ memory (backend/app/schemas/memory.py)

export interface Preferences {
  interests: string[];
  hotel_preferences: string[];
  dietary_needs: string[];
  avoid: string[];
  budget_level: string | null;
  travel_party: string | null;
  pace: string | null;
  home_city: string | null;
  citizenship: string | null;
  language: string | null;
}

export type TripStatus = "past" | "upcoming" | "unknown";

export interface SavedTrip {
  id: string;
  city: string;
  country: string | null;
  start_date: string | null;
  end_date: string | null;
  status: TripStatus;
  summary: string | null;
  travel_party: string | null;
  budget_level: string | null;
  interests: string[];
  places_recommended: string[];
  hotels_recommended: string[];
  places_visited: string[];
  open_items: string[];
  created_at: string | null;
}

export interface MemoryOverview {
  preferences: Preferences;
  trips: SavedTrip[];
  fine_tuning_chats: number;
  max_trips_in_note: number;
}

export interface MemoryChangeResponse {
  deleted_items: number | null;
  applies_from_next_conversation: boolean;
}

// classes/memory_extraction_services.py: ProfileUpdates and TripMemory
export type ProfileUpdates = Preferences;

export interface TripMemory {
  city: string;
  country: string | null;
  start_date: string | null;
  end_date: string | null;
  travel_party: string | null;
  budget_level: string | null;
  interests: string[];
  places_recommended: string[];
  hotels_recommended: string[];
  places_visited: string[];
  open_items: string[];
  summary: string;
}

export interface MemoryProposal {
  proposal_id: string;
  conversation_id: string;
  expires_at: string;
  profile_updates: ProfileUpdates;
  trips: TripMemory[];
}

export interface AcceptProposalRequest {
  include_profile: boolean;
  trip_indexes: number[] | null;
}

export interface AcceptProposalResponse {
  profile_updated: boolean;
  saved_trips: number;
  applies_from_next_conversation: boolean;
}

// ------------------------------------------------------------------ dictation (backend/app/schemas/speech.py)

/** Languages a recording can be in (SUPPORTED_LOCALES of classes/speech_to_text_services.py) */
export type SpeechLanguage = "pl-PL" | "en-US";

export interface SpeechConfig {
  enabled: boolean;
  languages: SpeechLanguage[];
  max_audio_seconds: number;
  /** of the WAV to send: mono, PCM 16-bit */
  sample_rate: number;
}

export interface TranscriptionResponse {
  text: string;
  language: SpeechLanguage;
  duration_seconds: number;
}
