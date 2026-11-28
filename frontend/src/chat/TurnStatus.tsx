import { useI18n } from "../i18n/i18nContext.ts";
import { SpecialistIcon } from "../ui/specialistIcon.tsx";
import type { TurnState } from "./chatReducer.ts";

/** What the concierge is doing now: the stage and the specialists working, announced to screen readers. */
export function TurnStatus({ turn }: { turn: TurnState | null }) {
  const { t } = useI18n();
  let text: string | null = null;
  if (turn) {
    text = turn.reconnecting ? t.status.reconnecting : t.status[turn.stage];
  }

  return (
    <div className="turn-status" role="status">
      {turn && text ? (
        <>
          <span className="turn-status__stage">
            <span className="spinner" aria-hidden="true" />
            {text}
          </span>
          {turn.specialists.map((specialist) => (
            <span key={specialist} className="chip chip--working">
              <SpecialistIcon specialist={specialist} />
              {t.status.specialistWorking(t.specialists[specialist])}
            </span>
          ))}
        </>
      ) : null}
    </div>
  );
}
