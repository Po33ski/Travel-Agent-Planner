import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Api } from "../api/api.ts";
import { ApiError } from "../api/errors.ts";
import type { SpeechConfig } from "../api/types.ts";
import { AuthContext, type AuthContextValue } from "../auth/authContext.ts";
import { I18nProvider } from "../i18n/I18nProvider.tsx";
import { useI18n } from "../i18n/i18nContext.ts";
import { ToastProvider } from "../notifications/ToastProvider.tsx";
import { useDictation } from "./dictationContext.ts";
import { DictationProvider } from "./DictationProvider.tsx";

// The conversion needs OfflineAudioContext, which jsdom does not have
vi.mock("./audio.ts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./audio.ts")>()),
  canRecordAudio: () => true,
  toSpeechWav: vi.fn(async () => ({ wav: new Blob(["wav"], { type: "audio/wav" }), durationSeconds: 2 })),
}));

class FakeMediaRecorder extends EventTarget {
  static instances: FakeMediaRecorder[] = [];
  static isTypeSupported = (type: string) => type === "audio/webm;codecs=opus";
  state: "inactive" | "recording" = "inactive";
  mimeType: string;

  constructor(_stream: MediaStream, options?: { mimeType?: string }) {
    super();
    this.mimeType = options?.mimeType ?? "";
    FakeMediaRecorder.instances.push(this);
  }

  start() {
    this.state = "recording";
  }

  stop() {
    this.state = "inactive";
    const data = Object.assign(new Event("dataavailable"), { data: new Blob(["opus"]) });
    this.dispatchEvent(data);
    this.dispatchEvent(new Event("stop"));
  }
}

const track = { stop: vi.fn() };
const stream = { getTracks: () => [track] } as unknown as MediaStream;
const CONFIG: SpeechConfig = { enabled: true, languages: ["pl-PL", "en-US"], max_audio_seconds: 60, sample_rate: 16000 };

function fakeApi(overrides: Partial<Api> = {}) {
  return {
    speechConfig: vi.fn(async () => CONFIG),
    transcribe: vi.fn(async (_audio: Blob, language: string) => ({
      text: language === "pl-PL" ? "Chcę jechać do Lizbony." : "I want to go to Lisbon.",
      language,
      duration_seconds: 2,
    })),
    ...overrides,
  } as unknown as Api;
}

function Harness({ onText }: { onText: (text: string) => void }) {
  const { state, actions } = useDictation();
  const { setLanguage } = useI18n();
  return (
    <div>
      <output data-testid="status">{state.available ? state.status : "unavailable"}</output>
      <output data-testid="language">{state.language}</output>
      <button type="button" onClick={() => void actions.start(onText)}>start</button>
      <button type="button" onClick={actions.stop}>stop</button>
      <button type="button" onClick={actions.cancel}>cancel</button>
      <button type="button" onClick={() => setLanguage("en")}>english</button>
    </div>
  );
}

function renderProvider(api: Api, onText = vi.fn()) {
  window.localStorage.setItem("travel-planner.v1.language", JSON.stringify("pl"));
  const auth = { api, state: {}, actions: {} } as unknown as AuthContextValue;
  render(
    <I18nProvider>
      <ToastProvider>
        <AuthContext value={auth}>
          <DictationProvider>
            <Harness onText={onText} />
          </DictationProvider>
        </AuthContext>
      </ToastProvider>
    </I18nProvider>,
  );
  return onText;
}

describe("DictationProvider", () => {
  beforeEach(() => {
    FakeMediaRecorder.instances = [];
    track.stop.mockClear();
    vi.stubGlobal("MediaRecorder", FakeMediaRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(async () => stream) },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
  });

  it("records, sends the WAV in the language of the interface and hands over the text", async () => {
    const api = fakeApi();
    const onText = renderProvider(api);
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("idle"));
    expect(screen.getByTestId("language")).toHaveTextContent("pl-PL");

    await userEvent.click(screen.getByText("start"));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("recording"));
    expect(FakeMediaRecorder.instances[0]?.mimeType).toBe("audio/webm;codecs=opus");

    await userEvent.click(screen.getByText("stop"));
    await waitFor(() => expect(onText).toHaveBeenCalledWith("Chcę jechać do Lizbony."));
    expect(api.transcribe).toHaveBeenCalledWith(expect.any(Blob), "pl-PL", expect.any(AbortSignal));
    expect(track.stop).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("idle"));
  });

  it("switches the spoken language with the PL | EN switch", async () => {
    const api = fakeApi();
    const onText = renderProvider(api);
    await userEvent.click(screen.getByText("english"));
    await waitFor(() => expect(screen.getByTestId("language")).toHaveTextContent("en-US"));

    await userEvent.click(screen.getByText("start"));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("recording"));
    await userEvent.click(screen.getByText("stop"));
    await waitFor(() => expect(onText).toHaveBeenCalledWith("I want to go to Lisbon."));
    expect(api.transcribe).toHaveBeenCalledWith(expect.any(Blob), "en-US", expect.any(AbortSignal));
  });

  it("throws a cancelled recording away", async () => {
    const api = fakeApi();
    const onText = renderProvider(api);
    await userEvent.click(screen.getByText("start"));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("recording"));
    await userEvent.click(screen.getByText("cancel"));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("idle"));
    expect(api.transcribe).not.toHaveBeenCalled();
    expect(onText).not.toHaveBeenCalled();
    expect(track.stop).toHaveBeenCalled();
  });

  it("tells the user when the browser refuses the microphone", async () => {
    vi.mocked(navigator.mediaDevices.getUserMedia).mockRejectedValueOnce(new DOMException("no", "NotAllowedError"));
    renderProvider(fakeApi());
    await userEvent.click(screen.getByText("start"));
    expect(await screen.findByText(/Brak dostępu do mikrofonu/)).toBeInTheDocument();
    expect(screen.getByTestId("status")).toHaveTextContent("idle");
  });

  it("shows the back end's error translated", async () => {
    const noMatch = new ApiError(
      { code: "SPEECH_NO_MATCH", message: "No speech was recognized.", request_id: null, details: null },
      422,
    );
    const onText = renderProvider(fakeApi({ transcribe: vi.fn(async () => Promise.reject(noMatch)) }));
    await userEvent.click(screen.getByText("start"));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("recording"));
    await act(async () => screen.getByText("stop").click());
    expect(await screen.findByText(/Nie rozpoznano mowy/)).toBeInTheDocument();
    expect(onText).not.toHaveBeenCalled();
  });

  it("stays hidden when the back end has no Speech", async () => {
    renderProvider(fakeApi({ speechConfig: vi.fn(async () => ({ ...CONFIG, enabled: false })) }));
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("unavailable"));
    await userEvent.click(screen.getByText("start"));
    expect(navigator.mediaDevices.getUserMedia).not.toHaveBeenCalled();
  });
});
