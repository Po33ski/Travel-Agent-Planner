import { memo } from "react";

import type { Hotel, HotelsPanel } from "../api/types.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { LinkIcon, MapIcon, StarIcon } from "../ui/icons.tsx";
import { formatNumber } from "../utils/format.ts";

/** One hotel search: the hotels the tool returned, the concierge's picks first. */
export const HotelsPanelView = memo(function HotelsPanelView({ panel }: { panel: HotelsPanel }) {
  const { t } = useI18n();
  const hotels = panel.hotels.toSorted((a, b) => Number(b.recommended) - Number(a.recommended));

  return (
    <section className="panel-card">
      <header className="panel-card__header">
        <h3 className="panel-card__title">{t.hotels.heading(panel.city)}</h3>
        <p className="panel-card__meta">
          {t.hotels.count(panel.hotels.length)}
          {panel.preferences ? ` · ${t.hotels.searchedFor(panel.preferences)}` : ""}
        </p>
        {panel.note ? <p className="panel-card__note">{panel.note}</p> : null}
      </header>
      <ul className="hotel-list">
        {hotels.map((hotel) => (
          <li key={`${hotel.name}-${hotel.address ?? ""}`}>
            <HotelCard hotel={hotel} />
          </li>
        ))}
      </ul>
    </section>
  );
});

function HotelCard({ hotel }: { hotel: Hotel }) {
  const { t, locale } = useI18n();
  const price = hotel.price_level ? (t.hotels.priceLevels[hotel.price_level] ?? null) : null;
  const features = [
    hotel.allows_dogs ? t.hotels.dogs : null,
    hotel.good_for_children ? t.hotels.children : null,
    hotel.parking.length > 0 ? t.hotels.parking : null,
  ].filter((feature): feature is string => feature !== null);

  return (
    <article className={`hotel${hotel.recommended ? " hotel--recommended" : ""}`}>
      {hotel.recommended ? <p className="badge badge--recommended">{t.hotels.recommended}</p> : null}
      <h4 className="hotel__name">{hotel.name}</h4>
      <p className="hotel__meta">
        {hotel.rating !== null ? (
          <span className="hotel__rating">
            <StarIcon width={16} height={16} className="hotel__star" />
            <span aria-hidden="true">{formatNumber(hotel.rating, locale)}</span>
            <span className="visually-hidden">{t.hotels.rating(formatNumber(hotel.rating, locale))}</span>
            {hotel.reviews_count !== null ? (
              <span className="hotel__reviews-count">({t.hotels.reviews(hotel.reviews_count)})</span>
            ) : null}
          </span>
        ) : null}
        {price ? <span className="chip chip--small">{price}</span> : null}
      </p>
      {hotel.address ? <p className="hotel__address">{hotel.address}</p> : null}
      {hotel.summary ? <p className="hotel__summary">{hotel.summary}</p> : null}
      {features.length > 0 ? (
        <ul className="hotel__features">
          {features.map((feature) => (
            <li key={feature} className="chip chip--small">
              {feature}
            </li>
          ))}
        </ul>
      ) : null}
      {hotel.reviews.length > 0 ? (
        <details className="hotel__reviews">
          <summary>
            {t.hotels.showReviews} ({hotel.reviews.length})
          </summary>
          <ul>
            {hotel.reviews.map((review, index) => (
              <li key={index}>
                {review.rating !== null ? <strong>{formatNumber(review.rating, locale)}★ </strong> : null}
                {review.text}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {hotel.website || hotel.google_maps_url ? (
        <p className="hotel__links">
          {hotel.website ? (
            <a className="link-button" href={hotel.website} target="_blank" rel="noopener noreferrer">
              <LinkIcon width={16} height={16} />
              {t.hotels.website}
            </a>
          ) : null}
          {hotel.google_maps_url ? (
            <a className="link-button" href={hotel.google_maps_url} target="_blank" rel="noopener noreferrer">
              <MapIcon width={16} height={16} />
              {t.hotels.map}
            </a>
          ) : null}
        </p>
      ) : null}
    </article>
  );
}
