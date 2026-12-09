import { createContext, use } from "react";

import type { SpeechLanguage } from "../api/types.ts";

/** starting: waiting for the microphone (the browser may be asking the user) */
export type DictationStatus = "idle" | "starting" | "recording" | "transcribing";

export interface DictationState {
  /** The back end has Speech and this browser can record: the microphone button is shown */
  available: boolean;
  status: DictationStatus;
  elapsedSeconds: number;
  maxSeconds: number;
  /** The language to speak in: follows the PL | EN switch */
  language: SpeechLanguage;
}

export interface DictationActions {
  /** Record; when the recording ends (stop() or the time limit), its text is passed to `onText`. */
  start: (onText: (text: string) => void) => Promise<void>;
  /** End the recording and transcribe it */
  stop: () => void;
  /** Throw the recording (or the transcription on its way) away */
  cancel: () => void;
}

export interface DictationContextValue {
  state: DictationState;
  actions: DictationActions;
}

export const DictationContext = createContext<DictationContextValue | null>(null);

export function useDictation(): DictationContextValue {
  const value = use(DictationContext);
  if (!value) throw new Error("useDictation() must be used inside <DictationProvider>");
  return value;
}
