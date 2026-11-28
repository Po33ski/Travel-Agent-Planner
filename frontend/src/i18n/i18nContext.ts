import { createContext, use } from "react";

import { en } from "./en.ts";
import { pl, type Translations } from "./pl.ts";

export type Language = "pl" | "en";

export const LANGUAGES: Language[] = ["pl", "en"];
export const DICTIONARIES: Record<Language, Translations> = { pl, en };

export interface I18nContextValue {
  language: Language;
  t: Translations;
  /** BCP 47 locale for Intl (dates, numbers) */
  locale: string;
  setLanguage: (language: Language) => void;
}

export const I18nContext = createContext<I18nContextValue | null>(null);

export function useI18n(): I18nContextValue {
  const value = use(I18nContext);
  if (!value) throw new Error("useI18n() must be used inside <I18nProvider>");
  return value;
}
