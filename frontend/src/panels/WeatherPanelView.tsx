import { memo } from "react";

import type { WeatherDay, WeatherPanel } from "../api/types.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { formatDay, formatNumber } from "../utils/format.ts";

/** The lowest and the highest temperature of a forecast, for the bars of its days. */
interface TemperatureRange {
  min: number;
  max: number;
}

function temperatureRange(days: WeatherDay[]): TemperatureRange | null {
  const values = days
    .flatMap((day) => [day.temp_min, day.temp_max])
    .filter((value): value is number => value !== null && Number.isFinite(value));
  return values.length > 0 ? { min: Math.min(...values), max: Math.max(...values) } : null;
}

/** One forecast: a row per day. */
export const WeatherPanelView = memo(function WeatherPanelView({ panel }: { panel: WeatherPanel }) {
  const { t } = useI18n();
  const range = temperatureRange(panel.days);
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
            <WeatherDayRow day={day} range={range} />
          </li>
        ))}
      </ol>
    </section>
  );
});

function WeatherDayRow({ day, range }: { day: WeatherDay; range: TemperatureRange | null }) {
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
      <TemperatureBar min={day.temp_min} max={day.temp_max} range={range} />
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

/** Where the day's minimum and maximum lie within the forecast's range; decoration next to the numbers. */
function TemperatureBar({ min, max, range }: { min: number | null; max: number | null; range: TemperatureRange | null }) {
  if (range === null || min === null || max === null) return null;
  const span = range.max - range.min;
  const low = Math.min(min, max);
  const high = Math.max(min, max);
  // Fractions of the track; the bar is at least as long as it is high (a day with one temperature is a dot)
  const start = span > 0 ? (low - range.min) / span : 0;
  const length = span > 0 ? (high - low) / span : 1;
  return (
    <div className="weather-day__range" aria-hidden="true">
      <span
        className="weather-day__range-bar"
        style={{
          left: `calc((100% - var(--dot)) * ${start.toFixed(4)})`,
          width: `calc((100% - var(--dot)) * ${length.toFixed(4)} + var(--dot))`,
        }}
      />
    </div>
  );
}
