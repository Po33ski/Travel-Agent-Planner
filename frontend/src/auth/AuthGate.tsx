import { useId, useState, type FormEvent, type ReactNode } from "react";

import { useI18n } from "../i18n/i18nContext.ts";
import { CompassIcon } from "../ui/icons.tsx";
import { LanguageSwitch } from "../ui/LanguageSwitch.tsx";
import { DEV_USER_PATTERN, useAuth } from "./authContext.ts";
import "./auth.css";

/** Shows the app only to a signed-in user; otherwise the sign-in, sign-up or status screen. */
export function AuthGate({ children }: { children: ReactNode }) {
  const { state } = useAuth();
  if (state.status === "signedIn") return children;
  return (
    <div className="auth-screen">
      <div className="auth-screen__language">
        <LanguageSwitch />
      </div>
      <main className="auth-card">
        <span className="brand-mark auth-card__logo" aria-hidden="true">
          <CompassIcon width={30} height={30} />
        </span>
        <AuthContent />
      </main>
    </div>
  );
}

function AuthContent() {
  const { t } = useI18n();
  const { state, actions } = useAuth();

  switch (state.status) {
    case "loading":
    case "signingIn":
      return (
        <p className="auth-card__status" role="status">
          <span className="spinner" aria-hidden="true" />
          {state.status === "loading" ? t.auth.connecting : t.auth.signingIn}
        </p>
      );

    case "notConfigured":
      return (
        <>
          <h1 className="auth-card__title">{t.auth.notConfiguredTitle}</h1>
          <p>{t.auth.notConfiguredText}</p>
          <button type="button" className="button" onClick={actions.retry}>
            {t.common.retry}
          </button>
        </>
      );

    case "unavailable":
      return (
        <>
          <h1 className="auth-card__title">{t.auth.unavailableTitle}</h1>
          <p>{t.auth.unavailableText}</p>
          <button type="button" className="button button--primary" onClick={actions.retry}>
            {t.common.retry}
          </button>
        </>
      );

    case "signedOut":
    case "signedIn":
      return state.mode === "dev" ? <DevSignIn /> : <EntraSignIn />;
  }
}

function EntraSignIn() {
  const { t } = useI18n();
  const { actions } = useAuth();
  return (
    <>
      <h1 className="auth-card__title">{t.auth.welcomeTitle}</h1>
      <p>{t.auth.welcomeText}</p>
      <div className="auth-card__actions">
        <button type="button" className="button button--primary button--large" onClick={() => void actions.signIn()}>
          {t.auth.signIn}
        </button>
        <button type="button" className="button button--large" onClick={() => void actions.signUp()}>
          {t.auth.signUp}
        </button>
      </div>
      <p className="muted small">{t.auth.signUpHint}</p>
    </>
  );
}

function DevSignIn() {
  const { t } = useI18n();
  const { actions } = useAuth();
  const inputId = useId();
  const [name, setName] = useState("");
  const valid = DEV_USER_PATTERN.test(name);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (valid) void actions.signInAsDevUser(name);
  }

  return (
    <>
      <h1 className="auth-card__title">{t.auth.welcomeTitle}</h1>
      <p>{t.auth.welcomeText}</p>
      <form className="auth-card__form" onSubmit={handleSubmit}>
        <p className="badge badge--dev">{t.auth.devTitle}</p>
        <p className="muted small">{t.auth.devText}</p>
        <label htmlFor={inputId}>{t.auth.devName}</label>
        <input
          id={inputId}
          className="input"
          value={name}
          onChange={(event) => setName(event.target.value.trim())}
          autoComplete="username"
          maxLength={40}
          aria-invalid={name !== "" && !valid}
          aria-describedby={`${inputId}-hint`}
          autoFocus
        />
        <p id={`${inputId}-hint`} className={`small ${name !== "" && !valid ? "error-text" : "muted"}`}>
          {t.auth.devNameInvalid}
        </p>
        <button type="submit" className="button button--primary button--large" disabled={!valid}>
          {t.auth.devSubmit}
        </button>
      </form>
    </>
  );
}
