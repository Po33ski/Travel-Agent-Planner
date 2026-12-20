import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { CompassIcon, EndIcon, LogoutIcon, MemoryIcon, PanelIcon } from "../ui/icons.tsx";
import { LanguageSwitch } from "../ui/LanguageSwitch.tsx";

interface HeaderProps {
  onOpenMemory: () => void;
  onEndConversation: () => void;
  canEnd: boolean;
  onTogglePanels: () => void;
  panelsOpen: boolean;
  unseenPanels: number;
}

export function Header({ onOpenMemory, onEndConversation, canEnd, onTogglePanels, panelsOpen, unseenPanels }: HeaderProps) {
  const { t } = useI18n();
  const { state, actions } = useAuth();
  const user = state.user;

  return (
    <header className="header">
      <div className="header__brand">
        <span className="brand-mark" aria-hidden="true">
          <CompassIcon width={22} height={22} />
        </span>
        <div>
          <h1 className="header__title">{t.app.title}</h1>
          <p className="header__subtitle">{t.app.subtitle}</p>
        </div>
      </div>

      <nav className="header__actions" aria-label={t.app.title}>
        <button
          type="button"
          className="header-button header-button--panels"
          onClick={onTogglePanels}
          aria-expanded={panelsOpen}
          aria-controls="side-panel"
        >
          <PanelIcon />
          <span className="header-button__label">{t.panels.open}</span>
          {unseenPanels > 0 ? (
            <span className="header-button__badge">
              {unseenPanels}
              <span className="visually-hidden"> {t.panels.newData}</span>
            </span>
          ) : null}
        </button>
        <button type="button" className="header-button" onClick={onOpenMemory}>
          <MemoryIcon />
          <span className="header-button__label">{t.memory.open}</span>
        </button>
        <button type="button" className="header-button" onClick={onEndConversation} disabled={!canEnd}>
          <EndIcon />
          <span className="header-button__label">{t.chat.endConversation}</span>
        </button>
        <LanguageSwitch />
        {user ? (
          <div className="header__user">
            <span className="header__user-name" title={user.username ?? undefined}>
              {user.name || user.username}
              {state.mode === "dev" ? <span className="badge badge--dev">{t.auth.devBadge}</span> : null}
            </span>
            <button type="button" className="header-button" onClick={() => void actions.signOut()}>
              <LogoutIcon />
              <span className="header-button__label">{t.auth.signOut}</span>
            </button>
          </div>
        ) : null}
      </nav>
    </header>
  );
}
