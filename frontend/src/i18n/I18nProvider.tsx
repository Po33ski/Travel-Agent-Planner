import { useEffect, useMemo, useState, type ReactNode } from "react";

import { readStored, writeStored } from "../utils/storage.ts";
import { DICTIONARIES, I18nContext, LANGUAGES, type I18nContextValue, type Language } from "./i18nContext.ts";

const STORAGE_KEY = "language";

function initialLanguage(): Language {
  const stored = readStored<string>(STORAGE_KEY);
  if (stored && (LANGUAGES as string[]).includes(stored)) return stored as Language;
  // First visit: the browser's language, Polish or English
  return navigator.language.toLowerCase().startsWith("pl") ? "pl" : "en";
}

/** The interface language (Polish or English) and its texts. The agents answer in the language the user writes in. */
export function I18nProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<Language>(initialLanguage);

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = DICTIONARIES[language].app.title;
  }, [language]);

  const value = useMemo<I18nContextValue>(() => {
    const t = DICTIONARIES[language];
    return {
      language,
      t,
      locale: t.meta.locale,
      setLanguage: (next) => {
        setLanguageState(next);
        writeStored(STORAGE_KEY, next);
      },
    };
  }, [language]);

  return <I18nContext value={value}>{children}</I18nContext>;
}
