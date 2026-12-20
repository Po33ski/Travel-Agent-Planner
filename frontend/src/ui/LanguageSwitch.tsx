import { DICTIONARIES, LANGUAGES, useI18n } from "../i18n/i18nContext.ts";

/** PL | EN switch of the interface language. */
export function LanguageSwitch() {
  const { language, setLanguage, t } = useI18n();
  return (
    <div className="segmented language-switch" role="group" aria-label={t.app.language}>
      {LANGUAGES.map((code) => {
        const meta = DICTIONARIES[code].meta;
        return (
          <button
            key={code}
            type="button"
            className="segmented__option language-switch__option"
            aria-pressed={language === code}
            lang={code}
            title={meta.name}
            onClick={() => setLanguage(code)}
          >
            <span aria-hidden="true">{meta.short}</span>
            <span className="visually-hidden">{meta.name}</span>
          </button>
        );
      })}
    </div>
  );
}
