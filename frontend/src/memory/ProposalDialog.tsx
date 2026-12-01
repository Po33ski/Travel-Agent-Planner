import { useState } from "react";

import type { MemoryProposal } from "../api/types.ts";
import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { Dialog } from "../ui/Dialog.tsx";
import { formatTime } from "../utils/format.ts";
import "./memory.css";
import { preferenceRows, tripDates } from "./memoryFormat.ts";

interface ProposalDialogProps {
  proposal: MemoryProposal | null;
  onClose: () => void;
}

/** What the memory extraction proposes to save; nothing is saved without the user's choice. */
export function ProposalDialog({ proposal, onClose }: ProposalDialogProps) {
  return proposal ? <ProposalForm key={proposal.proposal_id} proposal={proposal} onClose={onClose} /> : null;
}

function ProposalForm({ proposal, onClose }: { proposal: MemoryProposal; onClose: () => void }) {
  const { t, locale } = useI18n();
  const { api } = useAuth();
  const toasts = useToasts();
  const rows = preferenceRows(proposal.profile_updates, t);
  const [includeProfile, setIncludeProfile] = useState(rows.length > 0);
  const [trips, setTrips] = useState<boolean[]>(() => proposal.trips.map(() => true));
  const [working, setWorking] = useState(false);
  const nothingChosen = !includeProfile && !trips.some(Boolean);

  async function save() {
    setWorking(true);
    try {
      const result = await api.acceptProposal(proposal.proposal_id, {
        include_profile: includeProfile,
        trip_indexes: trips.flatMap((chosen, index) => (chosen ? [index] : [])),
      });
      toasts.showSuccess(t.proposal.saved);
      if (result.applies_from_next_conversation) toasts.showInfo(t.memory.appliesLater);
      onClose();
    } catch (error) {
      toasts.showError(error);
      setWorking(false);
    }
  }

  async function reject() {
    setWorking(true);
    try {
      await api.rejectProposal(proposal.proposal_id);
    } catch {
      // Expired or already gone: nothing is saved either way
    }
    toasts.showInfo(t.proposal.rejected);
    onClose();
  }

  return (
    <Dialog
      open
      onClose={() => void reject()}
      title={t.proposal.title}
      footer={
        <div className="dialog__actions">
          <button type="button" className="button" onClick={() => void reject()} disabled={working}>
            {t.proposal.reject}
          </button>
          <button type="button" className="button button--primary" onClick={() => void save()} disabled={working || nothingChosen}>
            {t.proposal.save}
          </button>
        </div>
      }
    >
      <p>{t.proposal.text}</p>
      <div className="memory">
        {rows.length > 0 ? (
          <section>
            <label className="check">
              <input type="checkbox" checked={includeProfile} onChange={(event) => setIncludeProfile(event.target.checked)} />
              <span className="memory__heading">{t.proposal.profile}</span>
            </label>
            <dl className="memory__preferences">
              {rows.map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </section>
        ) : null}

        {proposal.trips.length > 0 ? (
          <section>
            <h3 className="memory__heading">{t.proposal.trips}</h3>
            <ul className="trip-list">
              {proposal.trips.map((trip, index) => (
                <li key={`${trip.city}-${index}`} className="trip">
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={trips[index] ?? false}
                      onChange={(event) =>
                        setTrips((current) => current.map((value, i) => (i === index ? event.target.checked : value)))
                      }
                    />
                    <span className="trip__title">{[trip.city, trip.country].filter(Boolean).join(", ")}</span>
                  </label>
                  {tripDates(trip.start_date, trip.end_date, locale, t) ? (
                    <p className="trip__dates">{tripDates(trip.start_date, trip.end_date, locale, t)}</p>
                  ) : null}
                  {trip.summary ? <p className="trip__summary">{trip.summary}</p> : null}
                  {trip.places_recommended.length > 0 ? (
                    <p className="trip__summary">
                      <strong>{t.memory.tripFields.places_recommended}:</strong> {trip.places_recommended.join(", ")}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        <p className="muted small">{t.proposal.validUntil(formatTime(proposal.expires_at, locale))}</p>
      </div>
    </Dialog>
  );
}
