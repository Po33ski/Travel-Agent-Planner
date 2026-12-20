import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import type { HotelsPanel, WeatherPanel } from "../api/types.ts";
import { useChat } from "../chat/chatContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { CloseIcon, HotelIcon, WeatherIcon } from "../ui/icons.tsx";
import { HotelsPanelView } from "./HotelsPanelView.tsx";
import "./panels.css";
import { WeatherPanelView } from "./WeatherPanelView.tsx";

type Tab = "hotels" | "weather";
const TABS: Tab[] = ["hotels", "weather"];

interface SidePanelProps {
  /** Small screens only: the panel is a drawer; on wide screens it is always shown next to the chat */
  open: boolean;
  onClose: () => void;
}

/** Hotels and weather of the conversation, next to the chat (a drawer on small screens). */
export function SidePanel({ open, onClose }: SidePanelProps) {
  const { t } = useI18n();
  const { state } = useChat();
  const [chosenTab, setChosenTab] = useState<Tab | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const hotels = state.panels.filter((panel): panel is HotelsPanel => panel.kind === "hotels");
  const weather = state.panels.filter((panel): panel is WeatherPanel => panel.kind === "weather");
  // Until the user picks a tab, show the kind of the newest data
  const tab: Tab = chosenTab ?? (state.panels[0]?.kind === "weather" ? "weather" : "hotels");

  useEffect(() => {
    if (open) heading.current?.focus();
  }, [open]);

  function handleTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const next = TABS[(TABS.indexOf(tab) + 1) % TABS.length] ?? "hotels";
    setChosenTab(next);
    document.getElementById(`panel-tab-${next}`)?.focus();
  }

  return (
    <>
      <div className="side-panel__backdrop" data-open={open} onClick={onClose} aria-hidden="true" />
      <aside
        id="side-panel"
        className="side-panel"
        data-open={open}
        aria-labelledby="side-panel-title"
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) onClose();
        }}
      >
        <header className="side-panel__header">
          <h2 id="side-panel-title" className="side-panel__title" ref={heading} tabIndex={-1}>
            {t.panels.title}
          </h2>
          <button type="button" className="icon-button side-panel__close" onClick={onClose} aria-label={t.panels.close}>
            <CloseIcon />
          </button>
        </header>

        <div className="segmented tabs" role="tablist" aria-label={t.panels.title}>
          {TABS.map((name) => {
            const count = name === "hotels" ? hotels.length : weather.length;
            return (
              <button
                key={name}
                id={`panel-tab-${name}`}
                type="button"
                role="tab"
                className="segmented__option tabs__tab"
                aria-selected={tab === name}
                aria-controls={`panel-tabpanel-${name}`}
                tabIndex={tab === name ? 0 : -1}
                onClick={() => setChosenTab(name)}
                onKeyDown={handleTabKey}
              >
                {name === "hotels" ? <HotelIcon /> : <WeatherIcon />}
                {name === "hotels" ? t.panels.hotelsTab : t.panels.weatherTab}
                {count > 0 ? <span className="tabs__count">{count}</span> : null}
              </button>
            );
          })}
        </div>

        <div
          id={`panel-tabpanel-${tab}`}
          role="tabpanel"
          aria-labelledby={`panel-tab-${tab}`}
          className="side-panel__content"
        >
          {tab === "hotels" ? (
            hotels.length > 0 ? (
              hotels.map((panel) => <HotelsPanelView key={panel.id} panel={panel} />)
            ) : (
              <p className="side-panel__empty">{t.panels.emptyHotels}</p>
            )
          ) : weather.length > 0 ? (
            weather.map((panel) => <WeatherPanelView key={panel.id} panel={panel} />)
          ) : (
            <p className="side-panel__empty">{t.panels.emptyWeather}</p>
          )}
        </div>
      </aside>
    </>
  );
}
