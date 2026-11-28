import { useEffect, useRef, type ReactNode } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { useChat } from "./chatContext.ts";
import type { NoticeItem, TimelineItem } from "./chatReducer.ts";
import { AssistantMessage, UserMessage } from "./MessageBubble.tsx";
import { QuestionCard } from "./QuestionCard.tsx";

// Within this distance of the bottom the list follows new messages; further up, the user is reading
const STICK_TO_BOTTOM_PX = 120;

export function MessageList({ empty }: { empty: ReactNode }) {
  const { t } = useI18n();
  const { state, actions } = useChat();
  const container = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const busy = state.turn !== null;

  useEffect(() => {
    const element = container.current;
    if (element && atBottom.current) element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  }, [state.items.length, state.turn?.stage, state.turn?.specialists.length]);

  function handleScroll() {
    const element = container.current;
    if (!element) return;
    atBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < STICK_TO_BOTTOM_PX;
  }

  return (
    <div ref={container} className="message-list" onScroll={handleScroll}>
      {state.items.length === 0 ? (
        empty
      ) : (
        <div className="message-list__items" role="log" aria-label={t.chat.messages}>
          {state.items.map((item) => (
            <TimelineEntry
              key={item.id}
              item={item}
              busy={busy}
              onResend={actions.resendMessage}
              onAnswer={actions.answerQuestion}
            />
          ))}
        </div>
      )}
    </div>
  );
}

interface TimelineEntryProps {
  item: TimelineItem;
  busy: boolean;
  onResend: (id: string) => void;
  onAnswer: (questionId: string, answer: string | null) => Promise<boolean>;
}

function TimelineEntry({ item, busy, onResend, onAnswer }: TimelineEntryProps) {
  switch (item.kind) {
    case "user":
      return <UserMessage message={item} canResend={!busy} onResend={onResend} />;
    case "assistant":
      return <AssistantMessage message={item} />;
    case "question":
      return <QuestionCard question={item} onAnswer={onAnswer} />;
    case "notice":
      return <Notice notice={item} />;
  }
}

function Notice({ notice }: { notice: NoticeItem }) {
  const { t } = useI18n();
  const text =
    notice.notice === "memoryLoaded"
      ? t.chat.memoryLoaded
      : notice.notice === "cancelled"
        ? t.chat.cancelled
        : t.chat.conversationExpired;
  return <p className={`notice notice--${notice.notice}`}>{text}</p>;
}
