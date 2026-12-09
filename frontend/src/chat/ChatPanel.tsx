import { useState } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { useDictation } from "../speech/dictationContext.ts";
import { appendDictation } from "../speech/dictationText.ts";
import { useChat } from "./chatContext.ts";
import { Composer, MAX_MESSAGE_CHARS, type DictationControls } from "./Composer.tsx";
import { EmptyState } from "./EmptyState.tsx";
import { MessageList } from "./MessageList.tsx";
import "./chat.css";
import { TurnStatus } from "./TurnStatus.tsx";

/** The chat column: messages and questions, the turn's status and the input. */
export function ChatPanel() {
  const { t } = useI18n();
  const { state, actions } = useChat();
  const dictation = useDictation();
  // Shared by the input, the example requests of the empty state and the dictation
  const [draft, setDraft] = useState("");

  // The dictated text goes into the message box; the user checks it and sends it
  const dictationControls: DictationControls | undefined = dictation.state.available
    ? {
        status: dictation.state.status,
        elapsedSeconds: dictation.state.elapsedSeconds,
        maxSeconds: dictation.state.maxSeconds,
        language: dictation.state.language,
        onStart: () =>
          void dictation.actions.start((text) =>
            setDraft((current) => appendDictation(current, text, MAX_MESSAGE_CHARS)),
          ),
        onStop: dictation.actions.stop,
        onCancel: dictation.actions.cancel,
      }
    : undefined;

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
          dictation={dictationControls}
        />
      </div>
    </section>
  );
}
