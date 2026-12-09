import type { SpeechLanguage } from "../api/types.ts";
import type { Language } from "../i18n/i18nContext.ts";

/** The dictation language of each UI language: the PL | EN switch also picks the language to speak in. */
export const SPEECH_LANGUAGE: Record<Language, SpeechLanguage> = { pl: "pl-PL", en: "en-US" };

/** `text` added to the end of the draft (a space in between), cut to `maxChars`. */
export function appendDictation(draft: string, text: string, maxChars: number): string {
  const addition = text.trim();
  if (!addition) return draft;
  const base = draft.trimEnd();
  const separator = !base ? "" : /\n$/.test(draft) ? "\n" : " ";
  return `${base}${separator}${addition}`.slice(0, maxChars);
}

/** 75 -> "1:15" */
export function formatSeconds(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}
