import { useState } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { useChat } from "./chatContext.ts";
import { Composer } from "./Composer.tsx";
import { EmptyState } from "./EmptyState.tsx";
import { MessageList } from "./MessageList.tsx";
import "./chat.css";
import { TurnStatus } from "./TurnStatus.tsx";

/** The chat column: messages and questions, the turn's status and the input. */
export function ChatPanel() {
  const { t } = useI18n();
  const { state, actions } = useChat();
  // Shared by the input and the example requests of the empty state
  const [draft, setDraft] = useState("");

  return (
    <section className="chat" aria-label={t.chat.title}>
      <MessageList empty={<EmptyState onPickExample={setDraft} />} />
      <div className="chat__bottom">
        <TurnStatus turn={state.turn} />
        <Composer
          draft={draft}
          onDraftChange={setDraft}
          onSend={(text) => void actions.sendMessage(text)}
          onStop={() => void actions.stopTurn()}
          busy={state.turn !== null}
          canStop={Boolean(state.turn?.turnId)}
        />
      </div>
    </section>
  );
}
