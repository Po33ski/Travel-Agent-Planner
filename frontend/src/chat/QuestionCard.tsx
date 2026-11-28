import { useEffect, useId, useState, type FormEvent } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { SpecialistIcon } from "../ui/specialistIcon.tsx";
import { formatCountdown } from "../utils/format.ts";
import type { QuestionItem } from "./chatReducer.ts";

const MAX_ANSWER_CHARS = 1000;

interface QuestionCardProps {
  question: QuestionItem;
  onAnswer: (questionId: string, answer: string | null) => Promise<boolean>;
}

function secondsLeft(expiresAt: string): number {
  return (new Date(expiresAt).getTime() - Date.now()) / 1000;
}

/** A subagent's question (ask_user). The subagent waits for the answer until the question expires. */
export function QuestionCard({ question, onAnswer }: QuestionCardProps) {
  const { t } = useI18n();
  const inputId = useId();
  const [answer, setAnswer] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [remaining, setRemaining] = useState(() => secondsLeft(question.expiresAt));
  const open = question.state === "open";
  const specialistName = t.specialists[question.specialist];

  useEffect(() => {
    if (!open) return;
    const timer = window.setInterval(() => setRemaining(secondsLeft(question.expiresAt)), 1000);
    return () => window.clearInterval(timer);
  }, [open, question.expiresAt]);

  async function submit(value: string | null) {
    setSubmitting(true);
    const done = await onAnswer(question.id, value);
    setSubmitting(false);
    if (done) setAnswer("");
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const value = answer.trim();
    if (value) void submit(value);
  }

  const closedText =
    question.state === "answered"
      ? t.questions.answered
      : question.state === "skipped"
        ? t.questions.skipped
        : question.state === "expired"
          ? t.questions.expired
          : t.questions.cancelled;

  return (
    <article className={`question question--${question.state}`}>
      <header className="question__header">
        <span className="question__icon">
          <SpecialistIcon specialist={question.specialist} />
        </span>
        <h3 className="question__title">{t.questions.title(specialistName)}</h3>
        {open ? (
          <span className="question__timer" aria-live="off">
            {t.questions.timeLeft(formatCountdown(remaining))}
          </span>
        ) : null}
      </header>
      <p className="question__text">{question.question}</p>

      {open ? (
        <form className="question__form" onSubmit={handleSubmit}>
          <label htmlFor={inputId} className="visually-hidden">
            {t.questions.answerLabel}
          </label>
          <input
            id={inputId}
            className="input"
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            maxLength={MAX_ANSWER_CHARS}
            placeholder={t.questions.answerLabel}
            autoComplete="off"
            enterKeyHint="send"
            disabled={submitting}
            autoFocus
          />
          <div className="question__actions">
            <button type="submit" className="button button--primary" disabled={submitting || !answer.trim()}>
              {t.questions.answer}
            </button>
            <button type="button" className="button" onClick={() => void submit(null)} disabled={submitting}>
              {t.questions.skip}
            </button>
          </div>
        </form>
      ) : (
        <p className="question__closed">
          {closedText}
          {question.state === "answered" && question.answer ? (
            <>
              {": "}
              <q>{question.answer}</q>
            </>
          ) : null}
        </p>
      )}
    </article>
  );
}
