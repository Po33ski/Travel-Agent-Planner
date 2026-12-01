import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { CompassIcon } from "../ui/icons.tsx";

/** The start of a conversation: a greeting and example requests (a click puts one into the input). */
export function EmptyState({ onPickExample }: { onPickExample: (text: string) => void }) {
  const { t } = useI18n();
  const { state } = useAuth();
  const name = state.user?.name || t.auth.defaultName;

  return (
    <div className="empty-state">
      <span className="empty-state__icon" aria-hidden="true">
        <CompassIcon width={36} height={36} />
      </span>
      <p className="empty-state__greeting">{state.isNewUser ? t.auth.greetingNew(name) : t.auth.greetingBack(name)}</p>
      <h2 className="empty-state__title">{t.chat.emptyTitle}</h2>
      <p className="empty-state__text">{t.chat.emptyText}</p>
      <p className="empty-state__label">{t.chat.examplesLabel}</p>
      <ul className="empty-state__examples">
        {t.chat.examples.map((example) => (
          <li key={example}>
            <button type="button" className="chip chip--action" onClick={() => onPickExample(example)}>
              {example}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
