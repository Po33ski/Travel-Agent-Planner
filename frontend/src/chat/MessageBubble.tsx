import { lazy, Suspense } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { CompassIcon, RetryIcon } from "../ui/icons.tsx";
import type { AssistantMessageItem, UserMessageItem } from "./chatReducer.ts";

// react-markdown and remark-gfm load with the first reply, not with the page
const Markdown = lazy(() => import("./Markdown.tsx"));

interface UserMessageProps {
  message: UserMessageItem;
  canResend: boolean;
  onResend: (id: string) => void;
}

export function UserMessage({ message, canResend, onResend }: UserMessageProps) {
  const { t } = useI18n();
  return (
    <article className={`message message--user message--${message.state}`} aria-label={t.chat.you}>
      <p className="message__text">{message.text}</p>
      {message.state === "failed" ? (
        <div className="message__failed">
          <span>{t.chat.failed}</span>
          <button type="button" className="text-button" onClick={() => onResend(message.id)} disabled={!canResend}>
            <RetryIcon width={16} height={16} />
            {t.chat.resend}
          </button>
        </div>
      ) : null}
    </article>
  );
}

export function AssistantMessage({ message }: { message: AssistantMessageItem }) {
  const { t } = useI18n();
  // The refusal is shown in the interface language; the back end's sentence is English
  const outOfScope = message.replyKind === "out_of_scope";
  return (
    <article className={`message message--assistant${outOfScope ? " message--out-of-scope" : ""}`} aria-label={t.chat.concierge}>
      <div className="message__author" aria-hidden="true">
        <span className="message__avatar">
          <CompassIcon width={16} height={16} />
        </span>
        {t.chat.concierge}
      </div>
      {outOfScope ? (
        <p className="message__text">{t.chat.outOfScope}</p>
      ) : (
        <div className="message__markdown">
          <Suspense fallback={<p className="message__text message__text--plain">{message.text}</p>}>
            <Markdown text={message.text} />
          </Suspense>
        </div>
      )}
      {message.warnings.length > 0 ? (
        <ul className="message__warnings">
          {message.warnings.map((warning) =>
            t.warnings[warning] ? <li key={warning}>{t.warnings[warning]}</li> : null,
          )}
        </ul>
      ) : null}
    </article>
  );
}
