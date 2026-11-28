import { useCallback, useEffect, useState } from "react";

import type { MemoryChangeResponse, MemoryOverview, SavedTrip } from "../api/types.ts";
import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { Dialog } from "../ui/Dialog.tsx";
import { TrashIcon } from "../ui/icons.tsx";
import "./memory.css";
import { preferenceRows, tripDates } from "./memoryFormat.ts";

type Pending = { kind: "trip"; trip: SavedTrip } | { kind: "preferences" } | { kind: "all" };

const TRIP_LIST_FIELDS = ["places_recommended", "hotels_recommended", "places_visited", "open_items"] as const;

/** Everything saved about the user (/memory of the console chat), with the /forget commands. */
export function MemoryDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  // Mounted on every opening, so it starts with fresh data and no pending confirmation
  return open ? <MemoryDialogContent onClose={onClose} /> : null;
}

function MemoryDialogContent({ onClose }: { onClose: () => void }) {
  const { t, locale } = useI18n();
  const { api } = useAuth();
  const toasts = useToasts();
  const [overview, setOverview] = useState<MemoryOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState<Pending | null>(null);
  const [working, setWorking] = useState(false);

  // Read again after a change (called from the confirm handler)
  const reload = useCallback(async () => {
    try {
      setOverview(await api.getMemory());
    } catch (error) {
      toasts.showError(error);
    }
  }, [api, toasts]);

  useEffect(() => {
    let cancelled = false;
    api
      .getMemory()
      .then(
        (data) => {
          if (!cancelled) setOverview(data);
        },
        (error: unknown) => {
          if (!cancelled) toasts.showError(error);
        },
      )
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, toasts]);

  async function confirm() {
    if (!pending) return;
    setWorking(true);
    try {
      let result: MemoryChangeResponse;
      if (pending.kind === "trip") result = await api.deleteTrip(pending.trip.id);
      else if (pending.kind === "preferences") result = await api.clearPreferences();
      else result = await api.forgetAll();
      toasts.showSuccess(pending.kind === "all" ? t.memory.forgotten : t.memory.deleted);
      if (result.applies_from_next_conversation) toasts.showInfo(t.memory.appliesLater);
      setPending(null);
      await reload();
    } catch (error) {
      toasts.showError(error);
    } finally {
      setWorking(false);
    }
  }

  const confirmText =
    pending?.kind === "trip"
      ? t.memory.confirmDeleteTrip(pending.trip.city)
      : pending?.kind === "preferences"
        ? t.memory.confirmClearPreferences
        : pending?.kind === "all"
          ? t.memory.confirmForgetAll
          : "";

  const rows = overview ? preferenceRows(overview.preferences, t) : [];

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.memory.title}
      footer={
        pending ? (
          <div className="confirm" role="group" aria-label={t.common.confirm}>
            <p className="confirm__text">{confirmText}</p>
            <div className="confirm__actions">
              <button type="button" className="button" onClick={() => setPending(null)} disabled={working}>
                {t.common.cancel}
              </button>
              <button type="button" className="button button--danger" onClick={() => void confirm()} disabled={working} autoFocus>
                {t.common.delete}
              </button>
            </div>
          </div>
        ) : (
          <div className="dialog__actions">
            <button
              type="button"
              className="button"
              onClick={() => setPending({ kind: "preferences" })}
              disabled={!overview || rows.length === 0}
            >
              {t.memory.clearPreferences}
            </button>
            <button type="button" className="button button--danger" onClick={() => setPending({ kind: "all" })} disabled={!overview}>
              {t.memory.forgetAll}
            </button>
          </div>
        )
      }
    >
      {loading && !overview ? <p className="muted">{t.common.loading}</p> : null}
      {overview ? (
        <div className="memory">
          <section>
            <h3 className="memory__heading">{t.memory.preferences}</h3>
            {rows.length > 0 ? (
              <dl className="memory__preferences">
                {rows.map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="muted">{t.memory.noPreferences}</p>
            )}
          </section>

          <section>
            <h3 className="memory__heading">{t.memory.trips}</h3>
            {overview.trips.length > 0 ? (
              <>
                <p className="muted small">{t.memory.tripsNote(overview.max_trips_in_note)}</p>
                <ul className="trip-list">
                  {overview.trips.map((trip) => (
                    <li key={trip.id} className="trip">
                      <div className="trip__header">
                        <h4 className="trip__title">{[trip.city, trip.country].filter(Boolean).join(", ")}</h4>
                        <span className={`badge badge--${trip.status}`}>{t.memory.status[trip.status]}</span>
                        <button
                          type="button"
                          className="icon-button"
                          onClick={() => setPending({ kind: "trip", trip })}
                          aria-label={t.memory.deleteTrip(trip.city)}
                          title={t.memory.deleteTrip(trip.city)}
                        >
                          <TrashIcon />
                        </button>
                      </div>
                      {tripDates(trip.start_date, trip.end_date, locale, t) ? (
                        <p className="trip__dates">{tripDates(trip.start_date, trip.end_date, locale, t)}</p>
                      ) : null}
                      {trip.summary ? <p className="trip__summary">{trip.summary}</p> : null}
                      <dl className="trip__details">
                        {TRIP_LIST_FIELDS.filter((field) => trip[field].length > 0).map((field) => (
                          <div key={field}>
                            <dt>{t.memory.tripFields[field]}</dt>
                            <dd>{trip[field].join(", ")}</dd>
                          </div>
                        ))}
                      </dl>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="muted">{t.memory.noTrips}</p>
            )}
          </section>

          <p className="muted small">{t.memory.fineTuning(overview.fine_tuning_chats)}</p>
        </div>
      ) : null}
    </Dialog>
  );
}
