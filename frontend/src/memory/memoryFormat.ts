import type { Preferences } from "../api/types.ts";
import type { Translations } from "../i18n/pl.ts";
import { formatDate } from "../utils/format.ts";

// The order of the profile fields, as PROFILE_LABELS in classes/user_memory_services.py
export const PREFERENCE_FIELDS: (keyof Preferences)[] = [
  "interests",
  "hotel_preferences",
  "budget_level",
  "travel_party",
  "pace",
  "dietary_needs",
  "avoid",
  "home_city",
  "citizenship",
  "language",
];

/** The non-empty preferences as [label, value] pairs in the interface language. */
export function preferenceRows(preferences: Partial<Preferences>, t: Translations): [string, string][] {
  const rows: [string, string][] = [];
  for (const field of PREFERENCE_FIELDS) {
    const value = preferences[field];
    const text = Array.isArray(value)
      ? value.join(", ")
      : typeof value === "string"
        ? (t.memory.values[value] ?? value)
        : "";
    if (text) rows.push([t.memory.fields[field] ?? field, text]);
  }
  return rows;
}

export function tripDates(start: string | null, end: string | null, locale: string, t: Translations): string | null {
  if (start && end) return t.proposal.dates(formatDate(start, locale), formatDate(end, locale));
  if (start) return formatDate(start, locale);
  if (end) return formatDate(end, locale);
  return null;
}
