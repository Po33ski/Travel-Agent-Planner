import { useLayoutEffect, useRef, type FormEvent, type KeyboardEvent } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { SendIcon, StopIcon } from "../ui/icons.tsx";

// MAX_MESSAGE_CHARS of the back end (backend/app/core/settings.py)
export const MAX_MESSAGE_CHARS = 4000;
const COUNTER_FROM = MAX_MESSAGE_CHARS - 500;
const MAX_HEIGHT_PX = 200;

interface ComposerProps {
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  busy: boolean;
  /** The turn can be stopped once the server has started it */
  canStop: boolean;
}

export function Composer({ draft, onDraftChange, onSend, onStop, busy, canStop }: ComposerProps) {
  const { t } = useI18n();
  const textarea = useRef<HTMLTextAreaElement>(null);
  const text = draft.trim();

  // Grow with the text up to MAX_HEIGHT_PX, then scroll
  useLayoutEffect(() => {
    const element = textarea.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, MAX_HEIGHT_PX)}px`;
  }, [draft]);

  function send() {
    if (!text || busy) return;
    onSend(text);
    onDraftChange("");
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    send();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends, Shift+Enter is a new line; not while an IME composes a character
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <form className="composer" onSubmit={handleSubmit} id="composer">
      <label htmlFor="composer-input" className="visually-hidden">
        {t.chat.inputLabel}
      </label>
      <textarea
        id="composer-input"
        ref={textarea}
        className="composer__input"
        rows={1}
        value={draft}
        maxLength={MAX_MESSAGE_CHARS}
        placeholder={t.chat.inputPlaceholder}
        aria-describedby="composer-hint"
        enterKeyHint="send"
        onChange={(event) => onDraftChange(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <div className="composer__footer">
        {draft.length >= COUNTER_FROM ? (
          <span id="composer-hint" className="composer__hint composer__hint--counter">
            {draft.length} / {MAX_MESSAGE_CHARS}
          </span>
        ) : (
          <span id="composer-hint" className="composer__hint">
            {t.chat.inputHint}
          </span>
        )}
        {busy ? (
          <button type="button" className="button button--danger composer__button" onClick={onStop} disabled={!canStop}>
            <StopIcon />
            <span>{t.chat.stop}</span>
          </button>
        ) : (
          <button type="submit" className="button button--primary composer__button" disabled={!text}>
            <SendIcon />
            <span>{t.chat.send}</span>
          </button>
        )}
      </div>
    </form>
  );
}
