import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ApiError } from "../api/errors.ts";
import { I18nProvider } from "../i18n/I18nProvider.tsx";
import { TOAST_DURATION_MS, useToasts } from "./toastContext.ts";
import { ToastProvider } from "./ToastProvider.tsx";

function Trigger({ error }: { error: unknown }) {
  const toasts = useToasts();
  return (
    <button type="button" onClick={() => toasts.showError(error)}>
      fail
    </button>
  );
}

function renderWithProviders(error: unknown) {
  window.localStorage.setItem("travel-planner.v1.language", JSON.stringify("pl"));
  return render(
    <I18nProvider>
      <ToastProvider>
        <Trigger error={error} />
      </ToastProvider>
    </I18nProvider>,
  );
}

const busy = new ApiError(
  { code: "CONVERSATION_BUSY", message: "The concierge is still answering.", request_id: "abc123", details: null },
  409,
);

describe("ToastProvider", () => {
  afterEach(() => {
    vi.useRealTimers();
    window.localStorage.clear();
  });

  it("shows an error translated by its code, with the request id, for 5 seconds", () => {
    vi.useFakeTimers();
    renderWithProviders(busy);
    act(() => screen.getByRole("button", { name: "fail" }).click());

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Konsjerż wciąż odpowiada na poprzednią wiadomość.");
    expect(alert).toHaveTextContent("ID: abc123");

    act(() => vi.advanceTimersByTime(TOAST_DURATION_MS - 100));
    expect(screen.queryByRole("alert")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(200));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("can be closed before the 5 seconds are over", async () => {
    const user = userEvent.setup();
    renderWithProviders(busy);
    await user.click(screen.getByRole("button", { name: "fail" }));
    await user.click(screen.getByRole("button", { name: "Zamknij powiadomienie" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a network failure as NETWORK_ERROR", async () => {
    const user = userEvent.setup();
    renderWithProviders(new TypeError("Failed to fetch"));
    await user.click(screen.getByRole("button", { name: "fail" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Brak połączenia z serwerem.");
  });
});
