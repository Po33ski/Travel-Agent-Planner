import {
  useCallback,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { clientError, isAbortError, toApiError } from "../api/errors.ts";
import type { StreamEvent } from "../api/types.ts";
import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { readStored, removeStored, writeStored } from "../utils/storage.ts";
import { ChatContext, type ChatActions, type ChatContextValue } from "./chatContext.ts";
import { chatReducer, INITIAL_CHAT_STATE, type ChatState } from "./chatReducer.ts";

const MAX_RECONNECTS = 5;
const STORAGE_VERSION = 1;

interface StoredChat {
  version: number;
  userId: string;
  state: ChatState;
}

function newId(): string {
  return crypto.randomUUID();
}

function loadStoredChat(storageKey: string, userId: string): StoredChat | null {
  if (!userId) return null;
  const stored = readStored<StoredChat>(storageKey, "session");
  // Another layout or another user (shared browser): start empty
  if (!stored || stored.version !== STORAGE_VERSION || stored.userId !== userId || !stored.state) return null;
  return stored;
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        window.clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      },
      { once: true },
    );
  });
}

/**
 * The open conversation with the concierge. The only place that talks to the chat endpoints: it opens the
 * conversation on the first message, streams every turn, resumes a dropped stream from the last event, and keeps
 * the conversation in sessionStorage, so a reload of the page continues it.
 */
export function ChatProvider({ children }: { children: ReactNode }) {
  const { api, state: auth } = useAuth();
  const { t } = useI18n();
  const toasts = useToasts();
  const userId = auth.user?.user_id ?? "";
  const storageKey = `chat.${userId}`;

  // The conversation saved before a reload (sessionStorage), read once
  const [saved] = useState(() => loadStoredChat(storageKey, userId));
  const [state, dispatch] = useReducer(chatReducer, saved?.state ?? INITIAL_CHAT_STATE, (initial) => ({
    ...initial,
    // A message that was on its way when the page reloaded counts as not sent, unless its turn can be resumed
    items: initial.items.map((item) =>
      item.kind === "user" && item.state === "sending" ? { ...item, state: "failed" as const } : item,
    ),
    turn: null,
  }));
  // Read inside the async actions; the state of the render that started them would be stale
  const stateRef = useRef(state);
  useLayoutEffect(() => {
    stateRef.current = state;
  });
  const abortRef = useRef<AbortController | null>(null);

  // Follow a turn's stream until its "done" event; reconnect when the connection drops in between
  const streamTurn = useCallback(
    async (conversationId: string, start: (onEvent: (event: StreamEvent, id: number | null) => void, signal: AbortSignal) => Promise<void>, initial: { turnId: string | null; lastEventId: number }) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      let turnId = initial.turnId;
      let lastEventId = initial.lastEventId;
      let finished = false;
      const onEvent = (event: StreamEvent, id: number | null) => {
        if (id !== null) lastEventId = id;
        if (event.type === "turn_started") turnId = event.turn_id;
        if (event.type === "error") toasts.showError(event.error);
        if (event.type === "done") finished = true;
        dispatch({ type: "event", event, eventId: id });
      };

      try {
        await start(onEvent, controller.signal);
      } catch (error) {
        if (isAbortError(error)) return;
        if (!turnId) {
          // Refused before the turn started (validation, busy, rate limit, conversation gone)
          const apiError = toApiError(error);
          if (apiError.code === "CONVERSATION_NOT_FOUND") dispatch({ type: "conversationExpired", noticeId: newId() });
          else dispatch({ type: "turnFailed" });
          toasts.showError(apiError);
          return;
        }
      }

      for (let attempt = 1; !finished && turnId && attempt <= MAX_RECONNECTS; attempt++) {
        dispatch({ type: "reconnecting", value: true });
        try {
          await wait(Math.min(1000 * 2 ** (attempt - 1), 8000), controller.signal);
          await api.followTurn(conversationId, turnId, lastEventId, onEvent, controller.signal);
        } catch (error) {
          if (isAbortError(error)) return;
          const code = toApiError(error).code;
          if (code === "TURN_NOT_FOUND" || code === "CONVERSATION_NOT_FOUND") break;
        }
      }
      dispatch({ type: "reconnecting", value: false });
      if (!finished) {
        toasts.showError(clientError("STREAM_INTERRUPTED", "The answer could not be received."));
        dispatch({ type: "turnFailed" });
      }
    },
    [api, toasts],
  );

  const runTurn = useCallback(
    async (text: string) => {
      let conversationId = stateRef.current.conversationId;
      if (!conversationId) {
        try {
          const created = await api.createConversation();
          conversationId = created.conversation_id;
          dispatch({ type: "conversationStarted", conversationId, memoryLoaded: created.memory_loaded });
        } catch (error) {
          dispatch({ type: "turnFailed" });
          toasts.showError(error);
          return;
        }
      }
      const id = conversationId;
      await streamTurn(id, (onEvent, signal) => api.sendMessage(id, text, onEvent, signal), {
        turnId: null,
        lastEventId: 0,
      });
    },
    [api, streamTurn, toasts],
  );

  // ------------------------------------------------------------------ restore after a reload

  // Is the saved conversation still open on the server? Its turn may have gone on during the reload.
  // An effect event: it reads the current functions, and the effect runs once per mount, not when they change.
  const resumeSavedConversation = useEffectEvent(async (isCancelled: () => boolean) => {
    const conversationId = saved?.state.conversationId;
    if (!saved || !conversationId) return;
    try {
      const status = await api.getConversation(conversationId);
      const turn = saved.state.turn;
      // The server keeps the events of the last turn, finished or not: get the ones missed during the reload
      if (isCancelled() || !turn?.turnId || status.current_turn_id !== turn.turnId) return;
      const current = stateRef.current;
      dispatch({
        type: "restore",
        state: {
          ...current,
          items: current.items.map((item) =>
            item.kind === "user" && item.id === turn.userMessageId ? { ...item, state: "sent" as const } : item,
          ),
          turn: { ...turn, reconnecting: false },
        },
      });
      const turnId = turn.turnId;
      await streamTurn(
        conversationId,
        (onEvent, signal) => api.followTurn(conversationId, turnId, turn.lastEventId, onEvent, signal),
        { turnId, lastEventId: turn.lastEventId },
      );
    } catch (error) {
      // Only if the user has not started a new conversation in the meantime
      if (!isCancelled() && stateRef.current.conversationId === conversationId && toApiError(error).code === "CONVERSATION_NOT_FOUND") {
        dispatch({ type: "conversationExpired", noticeId: newId() });
      }
    }
  });

  useEffect(() => {
    let cancelled = false;
    void resumeSavedConversation(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!userId) return;
    if (state.items.length === 0 && !state.conversationId) removeStored(storageKey, "session");
    else writeStored(storageKey, { version: STORAGE_VERSION, userId, state } satisfies StoredChat, "session");
  }, [state, storageKey, userId]);

  // Stop listening when the user signs out (the provider unmounts)
  useEffect(() => () => abortRef.current?.abort(), []);

  // ------------------------------------------------------------------ actions

  const actions = useMemo<ChatActions>(
    () => ({
      sendMessage: async (text) => {
        if (stateRef.current.turn) return;
        dispatch({ type: "messageSent", id: newId(), text });
        await runTurn(text);
      },
      resendMessage: async (messageId) => {
        const current = stateRef.current;
        const message = current.items.find((item) => item.kind === "user" && item.id === messageId);
        if (current.turn || !message || message.kind !== "user") return;
        dispatch({ type: "messageResent", id: messageId });
        await runTurn(message.text);
      },
      stopTurn: async () => {
        const { conversationId, turn } = stateRef.current;
        if (!conversationId || !turn?.turnId) return;
        try {
          // The server ends the turn; its stream then sends "done" with status "cancelled"
          await api.cancelTurn(conversationId, turn.turnId);
        } catch (error) {
          toasts.showError(error);
        }
      },
      answerQuestion: async (questionId, answer) => {
        const conversationId = stateRef.current.conversationId;
        if (!conversationId) return false;
        try {
          await api.answerQuestion(conversationId, questionId, answer);
          dispatch({ type: "questionAnswered", questionId, answer });
          return true;
        } catch (error) {
          toasts.showError(error);
          return false;
        }
      },
      endConversation: async (save) => {
        const { conversationId, turn } = stateRef.current;
        if (turn) {
          toasts.showInfo(t.end.busy);
          return null;
        }
        if (!conversationId) {
          dispatch({ type: "reset" });
          return null;
        }
        try {
          if (!save) {
            await api.discardConversation(conversationId);
            dispatch({ type: "reset" });
            toasts.showInfo(t.end.discarded);
            return null;
          }
          const result = await api.endConversation(conversationId);
          dispatch({ type: "reset" });
          return result;
        } catch (error) {
          const apiError = toApiError(error);
          // Already gone on the server (idle timeout, restart): nothing left to end
          if (apiError.code === "CONVERSATION_NOT_FOUND") {
            dispatch({ type: "reset" });
            toasts.showInfo(t.end.ended);
          } else {
            toasts.showError(apiError);
          }
          return null;
        }
      },
      markPanelsSeen: () => dispatch({ type: "panelsSeen" }),
    }),
    [api, runTurn, t, toasts],
  );

  const value = useMemo<ChatContextValue>(() => ({ state, actions }), [state, actions]);
  return <ChatContext value={value}>{children}</ChatContext>;
}
