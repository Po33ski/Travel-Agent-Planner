import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { I18nProvider } from "../i18n/I18nProvider.tsx";
import type { Language } from "../i18n/i18nContext.ts";
import { Composer, type DictationControls } from "./Composer.tsx";

function controls(overrides: Partial<DictationControls> = {}): DictationControls {
  return {
    status: "idle",
    elapsedSeconds: 0,
    maxSeconds: 60,
    language: "en-US",
    onStart: vi.fn(),
    onStop: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  };
}

function renderComposer(dictation?: DictationControls, { draft = "", language = "en" as Language } = {}) {
  window.localStorage.setItem("travel-planner.v1.language", JSON.stringify(language));
  const onSend = vi.fn();
  render(
    <I18nProvider>
      <Composer
        draft={draft}
        onDraftChange={vi.fn()}
        onSend={onSend}
        onStop={vi.fn()}
        busy={false}
        canStop={false}
        dictation={dictation}
      />
    </I18nProvider>,
  );
  return { onSend };
}

describe("Composer dictation", () => {
  afterEach(() => window.localStorage.clear());

  it("has no microphone when dictation is not available", () => {
    renderComposer(undefined);
    expect(screen.queryByRole("button", { name: /dictate/i })).not.toBeInTheDocument();
  });

  it("names the language to speak in on the microphone", async () => {
    const dictation = controls();
    renderComposer(dictation);
    const mic = screen.getByRole("button", { name: "Dictate a message in English" });
    expect(mic).toHaveTextContent("EN");
    await userEvent.click(mic);
    expect(dictation.onStart).toHaveBeenCalledOnce();
  });

  it("speaks Polish with the Polish interface", () => {
    renderComposer(controls({ language: "pl-PL" }), { language: "pl" });
    expect(screen.getByRole("button", { name: "Dyktuj wiadomość po polsku" })).toHaveTextContent("PL");
  });

  it("shows the time while recording, and Done and cancel instead of Send", async () => {
    const dictation = controls({ status: "recording", elapsedSeconds: 12.4 });
    renderComposer(dictation, { draft: "Rome" });
    expect(screen.getByRole("status")).toHaveTextContent("Recording in English · 0:12 / 1:00");
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Stop recording and insert the text into the message" }));
    expect(dictation.onStop).toHaveBeenCalledOnce();
    await userEvent.click(screen.getByRole("button", { name: "Cancel recording" }));
    expect(dictation.onCancel).toHaveBeenCalledOnce();
  });

  it("does not send while the recording is transcribed", async () => {
    const { onSend } = renderComposer(controls({ status: "transcribing" }), { draft: "Rome" });
    expect(screen.getByRole("status")).toHaveTextContent("Transcribing…");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox"), "{Enter}");
    expect(onSend).not.toHaveBeenCalled();
  });
});
