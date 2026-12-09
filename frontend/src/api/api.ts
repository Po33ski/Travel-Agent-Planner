import type { ApiClient } from "./client.ts";
import type {
  AcceptProposalRequest,
  AcceptProposalResponse,
  AuthConfig,
  ConversationCreatedResponse,
  ConversationStatusResponse,
  EndConversationResponse,
  MemoryChangeResponse,
  MemoryOverview,
  SessionResponse,
  SpeechConfig,
  SpeechLanguage,
  StreamEvent,
  TranscriptionResponse,
} from "./types.ts";

const id = encodeURIComponent;

type OnEvent = (event: StreamEvent, eventId: number | null) => void;

/** The back end's endpoints (backend/README.md, "Endpoints"). */
export function createApi(client: ApiClient) {
  return {
    // --- sign-in
    authConfig: () => client.request<AuthConfig>("GET", "/api/v1/auth/config", { auth: false }),
    startSession: () => client.request<SessionResponse>("POST", "/api/v1/auth/session"),

    // --- conversations
    createConversation: () => client.request<ConversationCreatedResponse>("POST", "/api/v1/conversations"),
    getConversation: (conversationId: string) =>
      client.request<ConversationStatusResponse>("GET", `/api/v1/conversations/${id(conversationId)}`),
    sendMessage: (conversationId: string, message: string, onEvent: OnEvent, signal?: AbortSignal) =>
      client.stream("POST", `/api/v1/conversations/${id(conversationId)}/messages`, {
        body: { message },
        onEvent,
        signal,
      }),
    followTurn: (conversationId: string, turnId: string, after: number, onEvent: OnEvent, signal?: AbortSignal) =>
      client.stream("GET", `/api/v1/conversations/${id(conversationId)}/turns/${id(turnId)}/events`, {
        query: { after },
        onEvent,
        signal,
      }),
    cancelTurn: (conversationId: string, turnId: string) =>
      client.request<void>("POST", `/api/v1/conversations/${id(conversationId)}/turns/${id(turnId)}/cancel`),
    answerQuestion: (conversationId: string, questionId: string, answer: string | null) =>
      client.request<void>(
        "POST",
        `/api/v1/conversations/${id(conversationId)}/questions/${id(questionId)}/answer`,
        { body: { answer } },
      ),
    endConversation: (conversationId: string) =>
      client.request<EndConversationResponse>("POST", `/api/v1/conversations/${id(conversationId)}/end`),
    discardConversation: (conversationId: string) =>
      client.request<void>("DELETE", `/api/v1/conversations/${id(conversationId)}`),

    // --- memory
    getMemory: () => client.request<MemoryOverview>("GET", "/api/v1/memory"),
    deleteTrip: (tripId: string) => client.request<MemoryChangeResponse>("DELETE", `/api/v1/memory/trips/${id(tripId)}`),
    clearPreferences: () => client.request<MemoryChangeResponse>("DELETE", "/api/v1/memory/preferences"),
    forgetAll: () => client.request<MemoryChangeResponse>("DELETE", "/api/v1/memory", { query: { confirm: true } }),
    acceptProposal: (proposalId: string, body: AcceptProposalRequest) =>
      client.request<AcceptProposalResponse>("POST", `/api/v1/memory/proposals/${id(proposalId)}/accept`, { body }),
    rejectProposal: (proposalId: string) =>
      client.request<void>("DELETE", `/api/v1/memory/proposals/${id(proposalId)}`),

    // --- dictation
    speechConfig: () => client.request<SpeechConfig>("GET", "/api/v1/speech/config"),
    /** `audio`: WAV, mono, PCM 16-bit, at the config's sample rate */
    transcribe: (audio: Blob, language: SpeechLanguage, signal?: AbortSignal) =>
      client.request<TranscriptionResponse>("POST", "/api/v1/speech/transcriptions", {
        rawBody: audio,
        query: { language },
        signal,
      }),
  };
}

export type Api = ReturnType<typeof createApi>;
