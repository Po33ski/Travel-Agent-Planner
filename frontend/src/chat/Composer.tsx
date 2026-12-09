import { useLayoutEffect, useRef, type FormEvent, type KeyboardEvent } from "react";

import type { SpeechLanguage } from "../api/types.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import type { DictationStatus } from "../speech/dictationContext.ts";
import { formatSeconds } from "../speech/dictationText.ts";
import { CheckIcon, CloseIcon, MicIcon, SendIcon, StopIcon } from "../ui/icons.tsx";

// MAX_MESSAGE_CHARS of the back end (backend/app/core/settings.py)
export const MAX_MESSAGE_CHARS = 4000;
const COUNTER_FROM = MAX_MESSAGE_CHARS - 500;
const MAX_HEIGHT_PX = 200;

/** The microphone of the message box (src/speech/DictationProvider.tsx); absent when dictation is not available. */
export interface DictationControls {
  status: DictationStatus;
  elapsedSeconds: number;
  maxSeconds: number;
  language: SpeechLanguage;
  onStart: () => void;
  onStop: () => void;
  onCancel: () => void;
}

interface ComposerProps {
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  busy: boolean;
  /** The turn can be stopped once the server has started it */
  canStop: boolean;
  dictation?: DictationControls;
}

export function Composer({ draft, onDraftChange, onSend, onStop, busy, canStop, dictation }: ComposerProps) {
  const { t } = useI18n();
  const textarea = useRef<HTMLTextAreaElement>(null);
  const text = draft.trim();
  const dictating = dictation !== undefined && dictation.status !== "idle";
  const languageName = dictation ? t.dictation.languages[dictation.language] : "";

  // Grow with the text up to MAX_HEIGHT_PX, then scroll
  useLayoutEffect(() => {
    const element = textarea.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, MAX_HEIGHT_PX)}px`;
  }, [draft]);

  function send() {
    if (!text || busy || dictating) return;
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

  function hint() {
    if (dictation?.status === "recording") {
      return (
        <span id="composer-hint" className="composer__hint composer__hint--dictation" role="status">
          <span className="composer__rec-dot" aria-hidden="true" />
          {t.dictation.recording(
            formatSeconds(dictation.elapsedSeconds),
            formatSeconds(dictation.maxSeconds),
            languageName,
          )}
        </span>
      );
    }
    if (dictation?.status === "starting" || dictation?.status === "transcribing") {
      return (
        <span id="composer-hint" className="composer__hint composer__hint--dictation" role="status">
          <span className="spinner" aria-hidden="true" />
          {dictation.status === "starting" ? t.dictation.starting : t.dictation.transcribing}
        </span>
      );
    }
    if (draft.length >= COUNTER_FROM) {
      return (
        <span id="composer-hint" className="composer__hint composer__hint--counter">
          {draft.length} / {MAX_MESSAGE_CHARS}
        </span>
      );
    }
    return (
      <span id="composer-hint" className="composer__hint">
        {t.chat.inputHint}
      </span>
    );
  }

  function mainButton() {
    if (dictation?.status === "recording") {
      return (
        <button
          type="button"
          className="button button--primary composer__button"
          onClick={dictation.onStop}
          aria-label={t.dictation.doneLabel}
        >
          <CheckIcon />
          <span>{t.dictation.done}</span>
        </button>
      );
    }
    if (busy && !dictating) {
      return (
        <button type="button" className="button button--danger composer__button" onClick={onStop} disabled={!canStop}>
          <StopIcon />
          <span>{t.chat.stop}</span>
        </button>
      );
    }
    return (
      <button type="submit" className="button button--primary composer__button" disabled={!text || busy || dictating}>
        <SendIcon />
        <span>{t.chat.send}</span>
      </button>
    );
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
        {hint()}
        <div className="composer__actions">
          {dictation && dictating ? (
            <button
              type="button"
              className="icon-button composer__cancel"
              onClick={dictation.onCancel}
              aria-label={t.dictation.cancel}
              title={t.dictation.cancel}
            >
              <CloseIcon />
            </button>
          ) : null}
          {dictation && !dictating ? (
            <button
              type="button"
              className="icon-button composer__mic"
              onClick={dictation.onStart}
              aria-label={t.dictation.start(languageName)}
              title={t.dictation.start(languageName)}
            >
              <MicIcon />
              <span className="composer__mic-language" aria-hidden="true">
                {dictation.language.slice(0, 2).toUpperCase()}
              </span>
            </button>
          ) : null}
          {mainButton()}
        </div>
      </div>
    </form>
  );
}
