import type { Specialist } from "../api/types.ts";
import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { CompassIcon } from "../ui/icons.tsx";
import { SpecialistIcon } from "../ui/specialistIcon.tsx";

// The order in which the text of the empty state names them
const SPECIALISTS: Specialist[] = ["guide", "web", "weather", "hotel"];

/** The start of a conversation: a greeting and example requests (a click puts one into the input). */
export function EmptyState({ onPickExample }: { onPickExample: (text: string) => void }) {
  const { t } = useI18n();
  const { state } = useAuth();
  const name = state.user?.name || t.auth.defaultName;

  return (
    <div className="empty-state">
      <p className="empty-state__greeting">{state.isNewUser ? t.auth.greetingNew(name) : t.auth.greetingBack(name)}</p>
      <h2 className="empty-state__title">{t.chat.emptyTitle}</h2>
      <p className="empty-state__text">{t.chat.emptyText}</p>

      {/* The concierge and its specialists as stops of one route: decoration that repeats the text above */}
      <ol className="route" aria-hidden="true">
        <li className="route__stop route__stop--start">
          <span className="route__node">
            <CompassIcon width={22} height={22} />
          </span>
          <span className="route__name">{t.chat.concierge}</span>
        </li>
        {SPECIALISTS.map((specialist) => (
          <li key={specialist} className="route__stop">
            <span className="route__node">
              <SpecialistIcon specialist={specialist} />
            </span>
            <span className="route__name">{t.specialists[specialist]}</span>
          </li>
        ))}
      </ol>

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
