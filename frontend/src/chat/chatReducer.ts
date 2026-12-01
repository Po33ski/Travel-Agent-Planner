// State of the open conversation, changed only by the actions below (pure, so it can be tested without a browser).
// The stream events of a turn (backend/app/schemas/chat.py) are applied in the order they arrive.

import type {
  Panel,
  QuestionCloseReason,
  ReplyKind,
  Specialist,
  StreamEvent,
} from "../api/types.ts";

export interface UserMessageItem {
  kind: "user";
  id: string;
  text: string;
  state: "sending" | "sent" | "failed";
}

export interface AssistantMessageItem {
  kind: "assistant";
  id: string;
  replyKind: ReplyKind;
  text: string;
  warnings: string[];
}

export interface QuestionItem {
  kind: "question";
  id: string;
  specialist: Specialist;
  question: string;
  expiresAt: string;
  state: "open" | QuestionCloseReason;
  answer: string | null;
}

export interface NoticeItem {
  kind: "notice";
  id: string;
  notice: "memoryLoaded" | "cancelled" | "conversationExpired";
}

export type TimelineItem = UserMessageItem | AssistantMessageItem | QuestionItem | NoticeItem;

export interface TurnState {
  turnId: string | null;
  userMessageId: string;
  stage: "sending" | "scope_check" | "thinking";
  specialists: Specialist[];
  /** Sequence number of the last event received, to resume the stream after a dropped connection */
  lastEventId: number;
  reconnecting: boolean;
}

export interface ChatState {
  conversationId: string | null;
  items: TimelineItem[];
  /** Newest first */
  panels: Panel[];
  /** Panels that arrived while the side panel was closed (badge on small screens) */
  unseenPanels: number;
  turn: TurnState | null;
}

export type ChatAction =
  | { type: "conversationStarted"; conversationId: string; memoryLoaded: boolean }
  | { type: "messageSent"; id: string; text: string }
  | { type: "messageResent"; id: string }
  | { type: "event"; event: StreamEvent; eventId: number | null }
  | { type: "turnFailed" }
  | { type: "reconnecting"; value: boolean }
  | { type: "questionAnswered"; questionId: string; answer: string | null }
  | { type: "panelsSeen" }
  | { type: "conversationExpired"; noticeId: string }
  | { type: "reset" }
  | { type: "restore"; state: ChatState };

export const INITIAL_CHAT_STATE: ChatState = {
  conversationId: null,
  items: [],
  panels: [],
  unseenPanels: 0,
  turn: null,
};

function newTurn(userMessageId: string): TurnState {
  return { turnId: null, userMessageId, stage: "sending", specialists: [], lastEventId: 0, reconnecting: false };
}

function setUserMessageState(items: TimelineItem[], id: string, state: UserMessageItem["state"]): TimelineItem[] {
  return items.map((item) => (item.kind === "user" && item.id === id ? { ...item, state } : item));
}

function upsertPanels(current: Panel[], incoming: Panel[]): Panel[] {
  const byId = new Map(incoming.map((panel) => [panel.id, panel]));
  const updated = current.map((panel) => byId.get(panel.id) ?? panel);
  const known = new Set(current.map((panel) => panel.id));
  const added = incoming.filter((panel) => !known.has(panel.id)).reverse();
  return [...added, ...updated];
}

function applyEvent(state: ChatState, event: StreamEvent, eventId: number | null): ChatState {
  const turn = state.turn;
  const withTurn = (changes: Partial<TurnState>): TurnState | null =>
    turn ? { ...turn, ...changes, lastEventId: eventId ?? turn.lastEventId } : null;

  switch (event.type) {
    case "turn_started":
      return {
        ...state,
        items: turn ? setUserMessageState(state.items, turn.userMessageId, "sent") : state.items,
        turn: withTurn({ turnId: event.turn_id }),
      };

    case "status": {
      if (!turn) return state;
      if (event.stage === "scope_check" || event.stage === "thinking") {
        return { ...state, turn: withTurn({ stage: event.stage }) };
      }
      if (!event.specialist) return { ...state, turn: withTurn({}) };
      const others = turn.specialists.filter((specialist) => specialist !== event.specialist);
      const specialists = event.stage === "specialist_started" ? [...others, event.specialist] : others;
      return { ...state, turn: withTurn({ specialists }) };
    }

    case "question": {
      if (state.items.some((item) => item.kind === "question" && item.id === event.question_id)) {
        return { ...state, turn: withTurn({}) };
      }
      const question: QuestionItem = {
        kind: "question",
        id: event.question_id,
        specialist: event.specialist,
        question: event.question,
        expiresAt: event.expires_at,
        state: "open",
        answer: null,
      };
      return { ...state, items: [...state.items, question], turn: withTurn({}) };
    }

    case "question_closed":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "question" && item.id === event.question_id ? { ...item, state: event.reason } : item,
        ),
        turn: withTurn({}),
      };

    case "panel":
      return {
        ...state,
        panels: upsertPanels(state.panels, [event.panel]),
        unseenPanels: state.unseenPanels + 1,
        turn: withTurn({}),
      };

    case "reply": {
      const reply: AssistantMessageItem = {
        kind: "assistant",
        id: `reply-${event.turn_id}`,
        replyKind: event.kind,
        text: event.text,
        warnings: event.warnings,
      };
      if (state.items.some((item) => item.id === reply.id)) return { ...state, turn: withTurn({}) };
      return {
        ...state,
        items: [...state.items, reply],
        // The reply's panels mark the hotels the concierge named as recommended
        panels: upsertPanels(state.panels, event.panels),
        turn: withTurn({}),
      };
    }

    case "error":
      return {
        ...state,
        items: turn ? setUserMessageState(state.items, turn.userMessageId, "failed") : state.items,
        turn: withTurn({}),
      };

    case "done": {
      let items = state.items;
      if (event.status === "cancelled") {
        items = turn ? setUserMessageState(items, turn.userMessageId, "sent") : items;
        items = [...items, { kind: "notice", id: `cancelled-${event.turn_id}`, notice: "cancelled" }];
      }
      return { ...state, items, turn: null };
    }
  }
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "conversationStarted": {
      if (!action.memoryLoaded) return { ...state, conversationId: action.conversationId };
      // The conversation opens with the first message: the notice goes in front of that message
      const notice: NoticeItem = { kind: "notice", id: `memory-${action.conversationId}`, notice: "memoryLoaded" };
      const firstMessage = state.turn ? state.items.findIndex((item) => item.id === state.turn?.userMessageId) : -1;
      const items =
        firstMessage === -1
          ? [...state.items, notice]
          : [...state.items.slice(0, firstMessage), notice, ...state.items.slice(firstMessage)];
      return { ...state, conversationId: action.conversationId, items };
    }

    case "messageSent":
      return {
        ...state,
        items: [...state.items, { kind: "user", id: action.id, text: action.text, state: "sending" }],
        turn: newTurn(action.id),
      };

    case "messageResent":
      return { ...state, items: setUserMessageState(state.items, action.id, "sending"), turn: newTurn(action.id) };

    case "event":
      return applyEvent(state, action.event, action.eventId);

    case "turnFailed":
      return {
        ...state,
        items: state.turn ? setUserMessageState(state.items, state.turn.userMessageId, "failed") : state.items,
        turn: null,
      };

    case "reconnecting":
      return state.turn ? { ...state, turn: { ...state.turn, reconnecting: action.value } } : state;

    case "questionAnswered":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "question" && item.id === action.questionId
            ? { ...item, state: action.answer ? "answered" : "skipped", answer: action.answer }
            : item,
        ),
      };

    case "panelsSeen":
      return state.unseenPanels === 0 ? state : { ...state, unseenPanels: 0 };

    case "conversationExpired":
      return {
        ...state,
        conversationId: null,
        turn: null,
        items: [
          ...state.items.map((item) => (item.kind === "user" && item.state === "sending" ? { ...item, state: "failed" as const } : item)),
          { kind: "notice", id: action.noticeId, notice: "conversationExpired" },
        ],
      };

    case "reset":
      return INITIAL_CHAT_STATE;

    case "restore":
      return action.state;
  }
}

/** True while the concierge works on a message (one turn at a time). */
export function isBusy(state: ChatState): boolean {
  return state.turn !== null;
}
