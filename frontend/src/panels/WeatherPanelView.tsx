import { memo } from "react";

import type { WeatherDay, WeatherPanel } from "../api/types.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { formatDay, formatNumber } from "../utils/format.ts";

/** One forecast: a row per day. */
export const WeatherPanelView = memo(function WeatherPanelView({ panel }: { panel: WeatherPanel }) {
  const { t } = useI18n();
  return (
    <section className="panel-card">
      <header className="panel-card__header">
        <h3 className="panel-card__title">{t.weather.heading(panel.location)}</h3>
        <p className="panel-card__meta">
          {panel.resolved_address && panel.resolved_address !== panel.location ? `${panel.resolved_address} · ` : ""}
          {t.weather.days(panel.days.length)}
        </p>
      </header>
      <ol className="weather-days">
        {panel.days.map((day) => (
          <li key={day.date}>
            <WeatherDayRow day={day} />
          </li>
        ))}
      </ol>
    </section>
  );
});

function WeatherDayRow({ day }: { day: WeatherDay }) {
  const { t, locale } = useI18n();
  const temperature = (value: number | null) => (value === null ? "–" : `${formatNumber(value, locale, 0)}°`);
  const precipTypes = day.precip_types.map((type) => t.weather.precipTypes[type] ?? type).join(", ");

  return (
    <article className="weather-day">
      <div className="weather-day__main">
        <h4 className="weather-day__date">
          <time dateTime={day.date}>{formatDay(day.date, locale)}</time>
        </h4>
        <p className="weather-day__conditions">{day.conditions ?? ""}</p>
        <p className="weather-day__temps">
          <span className="weather-day__max">
            <span className="visually-hidden">{t.weather.max} </span>
            {temperature(day.temp_max)}
          </span>
          <span className="weather-day__min">
            <span className="visually-hidden">{t.weather.min} </span>
            {temperature(day.temp_min)}
          </span>
        </p>
      </div>
      <dl className="weather-day__details">
        {day.precip_probability !== null ? (
          <div>
            <dt>{t.weather.precipitation}</dt>
            <dd>
              {formatNumber(day.precip_probability, locale, 0)}%{precipTypes ? ` · ${precipTypes}` : ""}
            </dd>
          </div>
        ) : null}
        {day.wind_speed_kmh !== null ? (
          <div>
            <dt>{t.weather.wind}</dt>
            <dd>{formatNumber(day.wind_speed_kmh, locale, 0)} km/h</dd>
          </div>
        ) : null}
        {day.feels_like !== null ? (
          <div>
            <dt>{t.weather.feelsLike}</dt>
            <dd>{temperature(day.feels_like)}</dd>
          </div>
        ) : null}
        {day.sunrise && day.sunset ? (
          <div>
            <dt>
              {t.weather.sunrise} / {t.weather.sunset}
            </dt>
            <dd>
              {day.sunrise} – {day.sunset}
            </dd>
          </div>
        ) : null}
      </dl>
    </article>
  );
}
