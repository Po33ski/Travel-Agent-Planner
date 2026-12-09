import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { clientError, isAbortError } from "../api/errors.ts";
import type { SpeechConfig, SpeechLanguage } from "../api/types.ts";
import { useAuth } from "../auth/authContext.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { canRecordAudio, pickRecordingType, toSpeechWav, type SpeechWav } from "./audio.ts";
import { DictationContext, type DictationContextValue, type DictationStatus } from "./dictationContext.ts";
import { SPEECH_LANGUAGE } from "./dictationText.ts";

// The recorder stops this much before the back end's limit: its stop event comes a moment late
const STOP_MARGIN_SECONDS = 0.5;
// Shorter recordings are a click, not a message
const MIN_SECONDS = 0.4;
const TICK_MS = 200;

interface RecordingSession {
  stream: MediaStream;
  recorder: MediaRecorder;
  chunks: Blob[];
  timer: number;
  language: SpeechLanguage;
  onText: (text: string) => void;
  /** The time limit ended the recording */
  autoStopped: boolean;
  /** Cancelled, failed or the provider is gone: nothing is transcribed */
  cancelled: boolean;
  controller: AbortController;
}

function microphoneError(error: unknown) {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return clientError("MICROPHONE_DENIED", "The browser refused the microphone.");
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return clientError("MICROPHONE_NOT_FOUND", "No microphone was found.");
  }
  return clientError("RECORDING_FAILED", "The microphone could not be started.");
}

function stopTracks(stream: MediaStream) {
  for (const track of stream.getTracks()) track.stop();
}

/**
 * Dictation of chat messages: records the microphone, converts the recording to WAV (src/speech/audio.ts), sends
 * it to the back end (POST /api/v1/speech/transcriptions, Azure AI Speech) and hands the text to the message box.
 * Nothing is sent to the concierge here: the user checks the text and sends it like a typed message.
 *
 * Hidden (state.available = false) when the browser cannot record or the back end has no Speech
 * (GET /api/v1/speech/config). The language to speak in follows the PL | EN switch: pl-PL or en-US.
 */
export function DictationProvider({ children }: { children: ReactNode }) {
  const { api } = useAuth();
  const { t, language } = useI18n();
  const toasts = useToasts();
  const [supported] = useState(canRecordAudio);
  const [config, setConfig] = useState<SpeechConfig | null>(null);
  const [status, setStatus] = useState<DictationStatus>("idle");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  // Read inside the async actions and the recorder's events
  const phase = useRef<DictationStatus>("idle");
  const session = useRef<RecordingSession | null>(null);
  // Every start() and cancel() counts up: a microphone granted for an older start() is released
  const attempt = useRef(0);
  const texts = useRef(t);
  useLayoutEffect(() => {
    texts.current = t;
  }, [t]);

  const setPhase = useCallback((value: DictationStatus) => {
    phase.current = value;
    setStatus(value);
  }, []);

  useEffect(() => {
    if (!supported) return;
    let active = true;
    api.speechConfig().then(
      (value) => {
        if (active) setConfig(value);
      },
      () => {
        // No microphone button: Speech is not configured, or the back end is not ready yet
      },
    );
    return () => {
      active = false;
    };
  }, [api, supported]);

  const preferred = SPEECH_LANGUAGE[language];
  const speechLanguage: SpeechLanguage =
    !config || config.languages.includes(preferred) ? preferred : (config.languages[0] ?? preferred);

  // The recorder has stopped: transcribe what it recorded, unless the recording was thrown away
  const finish = useCallback(
    async (current: RecordingSession, speech: SpeechConfig) => {
      window.clearInterval(current.timer);
      stopTracks(current.stream);
      try {
        if (current.cancelled) return;
        setPhase("transcribing");
        let audio: SpeechWav;
        try {
          const recording = new Blob(current.chunks, { type: current.recorder.mimeType });
          audio = await toSpeechWav(recording, speech.sample_rate, speech.max_audio_seconds);
        } catch {
          throw clientError("RECORDING_FAILED", "The recording could not be read.");
        }
        if (current.cancelled) return;
        if (audio.durationSeconds < MIN_SECONDS) {
          toasts.showInfo(texts.current.dictation.tooShort);
          return;
        }
        if (current.autoStopped) toasts.showInfo(texts.current.dictation.autoStopped(speech.max_audio_seconds));
        const result = await api.transcribe(audio.wav, current.language, current.controller.signal);
        if (!current.cancelled) current.onText(result.text);
      } catch (error) {
        if (!current.cancelled && !isAbortError(error)) toasts.showError(error);
      } finally {
        if (session.current === current) {
          session.current = null;
          setPhase("idle");
        }
      }
    },
    [api, setPhase, toasts],
  );

  const start = useCallback(
    async (onText: (text: string) => void) => {
      const speech = config;
      if (!speech?.enabled || !supported || phase.current !== "idle") return;
      const thisAttempt = ++attempt.current;
      setPhase("starting");

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
      } catch (error) {
        if (thisAttempt !== attempt.current) return;
        setPhase("idle");
        toasts.showError(microphoneError(error));
        return;
      }
      // Cancelled while the browser was asking for the microphone
      if (thisAttempt !== attempt.current) {
        stopTracks(stream);
        return;
      }

      let recorder: MediaRecorder;
      try {
        const mimeType = pickRecordingType((type) => MediaRecorder.isTypeSupported(type));
        recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      } catch {
        stopTracks(stream);
        setPhase("idle");
        toasts.showError(clientError("RECORDING_FAILED", "The recorder could not be started."));
        return;
      }

      const current: RecordingSession = {
        stream,
        recorder,
        chunks: [],
        timer: 0,
        language: speechLanguage,
        onText,
        autoStopped: false,
        cancelled: false,
        controller: new AbortController(),
      };
      session.current = current;
      recorder.addEventListener("dataavailable", (event) => {
        if (event.data.size > 0) current.chunks.push(event.data);
      });
      recorder.addEventListener("error", () => {
        current.cancelled = true;
        toasts.showError(clientError("RECORDING_FAILED", "The recording failed."));
      });
      recorder.addEventListener("stop", () => void finish(current, speech));

      const limit = speech.max_audio_seconds - STOP_MARGIN_SECONDS;
      const startedAt = performance.now();
      current.timer = window.setInterval(() => {
        const seconds = (performance.now() - startedAt) / 1000;
        setElapsedSeconds(Math.min(seconds, speech.max_audio_seconds));
        if (seconds >= limit && recorder.state === "recording") {
          current.autoStopped = true;
          recorder.stop();
        }
      }, TICK_MS);
      setElapsedSeconds(0);
      recorder.start();
      setPhase("recording");
    },
    [config, finish, setPhase, speechLanguage, supported, toasts],
  );

  const stop = useCallback(() => {
    const recorder = session.current?.recorder;
    if (recorder?.state === "recording") recorder.stop();
  }, []);

  const cancel = useCallback(() => {
    attempt.current++;
    const current = session.current;
    if (!current) {
      // Still waiting for the microphone: start() releases it when it comes
      if (phase.current === "starting") setPhase("idle");
      return;
    }
    current.cancelled = true;
    current.controller.abort();
    if (current.recorder.state !== "inactive") current.recorder.stop();
  }, [setPhase]);

  // Sign-out or another user: release the microphone and drop what is on its way
  const discard = useCallback(() => {
    attempt.current++;
    phase.current = "idle";
    const current = session.current;
    session.current = null;
    if (!current) return;
    current.cancelled = true;
    current.controller.abort();
    window.clearInterval(current.timer);
    stopTracks(current.stream);
    if (current.recorder.state !== "inactive") current.recorder.stop();
  }, []);
  useEffect(() => discard, [discard]);

  const value = useMemo<DictationContextValue>(
    () => ({
      state: {
        available: supported && Boolean(config?.enabled),
        status,
        elapsedSeconds,
        maxSeconds: config?.max_audio_seconds ?? 60,
        language: speechLanguage,
      },
      actions: { start, stop, cancel },
    }),
    [cancel, config, elapsedSeconds, speechLanguage, start, status, stop, supported],
  );

  return <DictationContext value={value}>{children}</DictationContext>;
}
