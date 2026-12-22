# Travel Planner web front end (React + TypeScript + Vite)

A single-page app for the concierge: the chat in the middle, the hotels and weather the specialists found beside it, dictation of messages, a Polish and an English interface, and sign-in with Microsoft Entra External ID. It talks only to the FastAPI back end (`../backend`).

- [Run it locally](#run-it-locally)
- [What the user sees](#what-the-user-sees)
- [How it works](#how-it-works)
- [Dictation](#dictation)
- [Errors](#errors)
- [Languages](#languages)
- [Visual design](#visual-design)
- [Responsive layout and accessibility](#responsive-layout-and-accessibility)
- [Sign-in](#sign-in)
- [Tests and checks](#tests-and-checks)
- [Production image](#production-image)
- [Layout](#layout)
- [Keep in sync with the back end](#keep-in-sync-with-the-back-end)

## Run it locally

Node 22.12 or newer (developed with Node 24).

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173, /api and /health are forwarded to http://localhost:8000
```

Start the back end first (`backend/README.md`). Until the app registrations exist, run the back end with `AUTH_DEV_BYPASS=true`: the front end then shows a *developer mode* sign-in with a test user name. Another back-end address: `BACKEND_URL` in `frontend/.env.local` (see `.env.example`).

## What the user sees

- **Sign-in screen**: *Sign in* / *Create an account* (Entra External ID), or the test user name in developer mode. The first sign-in creates the profile (`POST /api/v1/auth/session`); the greeting says so.
- **Chat**: a greeting, the concierge and its four specialists drawn as stops of one route, example requests to start with (a click puts one into the input), the user's messages (mint bubbles) and the concierge's replies (on the page under its mark; Markdown: headings, lists, tables, links). While the concierge works, a status line shows the stage (scope check, planning) and which specialists are working. *Stop* ends the turn.
- **Dictation**: a microphone button in the input, marked with the language to speak in (**PL** or **EN**, the language of the interface). While recording: a red dot, the time out of 1:00, *Done* (puts the text into the input) and a cancel button; then *Transcribing…*. The text is added to what is already in the input; the user corrects it and sends it as usual. Shown only when the back end has Speech and the browser can record.
- **Questions of the specialists**: a card with the question, an answer field, *Answer* / *Skip* and the time left (180 s); an answered, skipped or expired question stays in the conversation.
- **Hotels and weather**: a side panel with two tabs. Hotel cards (the ones the concierge recommends first, with a badge; rating, reviews, price level, address, summary, features, reviews, website and Google Maps links) and daily forecasts (date, conditions, max/min temperature with a bar of the day's range on the whole forecast's range, precipitation, wind, feels-like, sunrise and sunset). The data comes from the tools, validated by the back end.
- **End the conversation**: *End and propose* saves it and shows what the concierge proposes to remember (preferences and trips, each with a checkbox); *End without saving* discards it.
- **My memory**: everything saved about the user (preferences, trips, number of conversations saved for training); delete a trip, the preferences or everything, each with a confirmation.

## How it works

- **API client** (`src/api/client.ts`): adds the authentication headers to every request, retries once with a new token after `AUTH_TOKEN_EXPIRED`, turns every failure (also a network error or a non-JSON proxy page) into an `ApiError` with the back end's error shape.
- **Chat stream** (`src/api/sse.ts`): a turn's events come as Server-Sent Events over `fetch()` (EventSource cannot send the `Authorization` header). The parser follows the WHATWG rules (chunks split anywhere, `\r\n`, comments, multi-line data). The sequence number of each event is kept.
- **Chat state** (`src/chat/chatReducer.ts`, a pure reducer) and **ChatProvider** (`src/chat/ChatProvider.tsx`): opens the conversation with the first message, sends messages, applies the events, resumes a dropped stream from the last event (up to 5 attempts with back-off), stops turns, answers questions, ends the conversation. The open conversation is kept in `sessionStorage` (per user), so a reload continues it, including a turn that went on during the reload.
- **State in providers**: `I18nProvider` (language), `ToastProvider` (notifications), `AuthProvider` (who is signed in, the API client), `ChatProvider` (the conversation), `DictationProvider` (the microphone). Components use their `state` and `actions` only.
- **Bundles**: MSAL is loaded only when sign-in is configured, react-markdown with the first reply; the main bundle is about 90 kB gzip.

## Dictation

`DictationProvider` (`src/speech/`) records, converts and sends the recording; `Composer` shows the controls; `ChatPanel` puts the returned text into the draft (`appendDictation`). The back end transcribes it with Azure AI Speech (`../backend/README.md`, *Dictation*).

- **Availability**: the microphone is shown when `GET /api/v1/speech/config` answers `enabled: true` and the browser has a secure context, `getUserMedia`, `MediaRecorder` and `OfflineAudioContext` (`canRecordAudio`). Otherwise it is not there, and the chat works as before.
- **Language**: `pl-PL` or `en-US`, from the PL | EN switch (`SPEECH_LANGUAGE`), fixed when the recording starts. Azure gets one language per request and does not detect it, so the switch has to match what the user says.
- **Recording**: `MediaRecorder` in the browser's own format (WebM/Opus, MP4/AAC in Safari), with echo cancellation, noise suppression and automatic gain. It stops itself half a second before `max_audio_seconds` (60) and says so; recordings under 0.4 s are dropped.
- **Conversion** (`src/speech/audio.ts`): the REST API for short audio takes only WAV, so `OfflineAudioContext` decodes the recording and resamples it to 16 kHz, the channels are mixed to mono and written as 16-bit PCM WAV (`encodeWav`). One minute is about 1.9 MB.
- **Cancel** stops the recording or aborts the upload, and nothing is inserted. Signing out or switching the user releases the microphone (the provider sits inside `ChatProvider`, which is keyed by the user).
- **Permissions-Policy**: `vercel.json` allows the microphone for this origin only (`microphone=(self)`); camera, geolocation and payment stay off. The browser asks the user the first time.
- Errors: the back end's `SPEECH_*` codes, and `MICROPHONE_DENIED`, `MICROPHONE_NOT_FOUND`, `RECORDING_FAILED` from the browser, are notifications like any other.

## Errors

Every error is shown for **5 seconds** in a notification at the top right (top on phones), with a close button and the request ID (`X-Request-ID`, also in the back end's logs):

- errors of the API (`{"error": {code, message, request_id}}`) and the `error` events of a chat stream, translated by their `code` (`src/i18n/*.ts`, `errors`); an unknown code shows the back end's English message;
- errors of the front end itself: `NETWORK_ERROR`, `STREAM_INTERRUPTED`, `SIGN_IN_FAILED`, `MICROPHONE_DENIED`, `MICROPHONE_NOT_FOUND`, `RECORDING_FAILED`, `UNKNOWN_ERROR`.

A message whose turn failed is marked *Not sent* with *Send again*. The notifications are a popover in the browser's top layer, so they also show above an open dialog. Non-fatal findings of the back end's reply validation (`WORD_LIMIT_EXCEEDED`, `REPLY_TRUNCATED`, `PANEL_DATA_INVALID`) are a small note under the reply.

## Languages

Polish and English, switched with **PL | EN** in the header (also on the sign-in screen). The texts are TypeScript objects: `src/i18n/pl.ts` and `src/i18n/en.ts`; `en` has the type of `pl`, so a missing or extra key is a compile error, and every error code must have a text (`satisfies Record<ErrorCode, string>`). Plural forms use `Intl.PluralRules` (1 hotel, 2 hotele, 5 hoteli); dates and numbers use the language's locale. The choice is remembered (`localStorage`); the first visit follows the browser's language. The concierge answers in the language the user writes in; the interface language does not change that. The scope guard's refusal is shown in the interface language (`kind: "out_of_scope"`).

## Visual design

White and pastel green, few colours, one typeface. The tokens are CSS custom properties at the top of `src/styles/global.css`; the components use only them.

| Token | Light | Use |
|---|---|---|
| `--bg`, `--surface` | `#ffffff` | Page, cards, input, dialogs |
| `--mist`, `--mist-strong` | `#f4f8f5`, `#e8f0eb` | Side panel, tracks of the segmented controls, quiet fills |
| `--mint`, `--mint-hover`, `--mint-soft` | `#cdebd8`, `#b6e0c5`, `#e6f4eb` | Primary buttons, the brand mark, the user's messages, selected and working states |
| `--green`, `--green-ink` | `#23704c`, `#123a28` | Links, icons, focus ring, the ring of a chosen option; text on mint |
| `--text`, `--muted`, `--line` | `#15231b`, `#5a6a61`, `#e2ebe5` | Text, secondary text, hairlines |
| `--danger`, `--danger-soft` | `#b3261e`, `#fdecea` | Only errors, *Stop* and deleting |

- **Dark theme**: the same roles on deep green-grey (`--bg` `#0e1411`, `--surface` `#141c18`), with pastel green (`#a6dcba`) as the primary fill. It follows the system setting.
- **Type**: Manrope (variable, weights 200–800), self-hosted from `@fontsource-variable/manrope` and imported in `src/main.tsx`, so the files come from this origin (CSP `font-src 'self'`) and only the Latin and Latin Extended subsets are downloaded for Polish and English (about 40 kB). `vite.config.ts` never inlines fonts: a subset under 4 kB would otherwise become a `data:` URL, which the CSP blocks. A scale of 12, 14, 16, 18, 21, 24 px and 32–48 px for the empty state's heading; labels in sentence case.
- **Shapes**: larger radii for larger, outer surfaces (28 px the input, the side panel and dialogs; 20 px cards and bubbles; 14 px fields), pills for buttons, chips and the segmented controls (*PL | EN*, the panel's tabs). The chosen option of a segmented control is a mint pill with a 1 px green ring: mint alone is too close to the track (1.1:1 in light), the ring keeps the state at 3:1 or more in both themes (WCAG 1.4.11); in forced-colours mode an outline takes its place. The chosen tab's count turns the colours round (green-ink with mint), so it does not vanish on the pill. Shadows, tinted green, only on what floats: the input, a recommended hotel, an open question, dialogs, notifications.
- **The route**: the one decorative element. The empty state shows the concierge and the four specialists (the same icons as in the status line and their questions) as stops on a dashed line, drawn once when it appears. It repeats the text above it, so it is hidden from screen readers; under 480 px the concierge's stop is left out.
- **Motion** only answers an action (a dialog or sheet opening, a pressed button, a working specialist) or draws the route once; it animates transforms, never leaves anything invisible, and stops with `prefers-reduced-motion`.

## Responsive layout and accessibility

| Width | Layout |
|---|---|
| ≥ 1024 px | Chat and the side panel next to each other (a mist sheet, 400 px, 440 px from 1440 px) |
| 640–1023 px | Chat full width; the panel is a drawer from the right (header button with a badge for new data) |
| < 640 px | Panel and dialogs are bottom sheets; header icons only; the send button is an icon |

`100dvh` and safe-area insets (notches, home indicator), touch targets of at least 40 px, 16 px text in the inputs (no zoom on iOS), no horizontal scrolling (checked at 375, 768, 1024 and 1440 px). Light and dark theme follow the system. Native `<dialog>` (focus stays inside, Esc closes), a skip link to the input, `role="log"` for the messages and `role="status"` for the turn's stage, `role="alert"` for errors, tabs with arrow keys, visible focus, `prefers-reduced-motion`.

## Sign-in

`AuthProvider` asks `GET /api/v1/auth/config`:

- `dev_bypass: true`: a test user name, sent as `X-Dev-User` (development only).
- `enabled: true`: MSAL.js v5 (`src/auth/msalSession.ts`) with the authority `https://travelplannercustomers.ciamlogin.com/` and the SPA client ID. *Sign in* and *Create an account* (`prompt: "create"`) redirect to the user flow's hosted pages; tokens for `api://<API client ID>/access_as_user` are cached in `localStorage` (encrypted by MSAL) and renewed silently.
- neither: a "sign-in is not configured yet" screen.

MSAL v5 returns every answer of the identity provider through a **redirect bridge** page: `redirect.html` (built as a second Vite entry, script `src/redirect.ts`). It is the redirect URI to register on the `travel-planner-web` app registration (platform *Single-page application*): `http://localhost:5173/redirect.html` for development and `https://<project>.vercel.app/redirect.html` in production. It must be served from this origin, without a `Cross-Origin-Opener-Policy` header and with `Cache-Control: no-store` (`vercel.json` does both).

## Tests and checks

```powershell
npm test             # Vitest + Testing Library (jsdom): 58 tests
npm run lint         # ESLint with the React Hooks / React Compiler rules
npm run typecheck    # tsc -b
npm run build        # production build to dist/
```

The tests cover the stream parser (split chunks, `\r\n`, multi-byte characters), the API client (headers, error shape, token renewal, public endpoints, network errors), the chat reducer (a whole turn, errors and resend, questions, cancel, expired conversation, replayed events), the translations (same keys, every error code, Polish plurals), the notifications (translated, request ID, gone after 5 s, closable), the question card, dictation (the WAV encoder and mono mix, the recording format, inserting the text into the draft, the microphone controls of the input, and `DictationProvider` with a fake `MediaRecorder`: both languages, cancel, a refused microphone, a back-end error, Speech not configured) and the Content Security Policy (`config/csp.test.ts`).

## Production (Vercel)

Vercel serves the static build; no container. GitHub Actions deploys it on every push to the branch `deploy` that changes `frontend/` (`../.github/workflows/frontend.yml`, set-up in `../deploy/README.md`):

```powershell
# what the workflow runs, from frontend/ (VITE_API_BASE_URL = the repository variable API_URL)
vercel pull --yes --environment=production
$env:VITE_API_BASE_URL = "https://<API_DOMAIN>"; vercel build --prod
vercel deploy --prebuilt --prod
```

- The browser calls the back end directly at `VITE_API_BASE_URL` (cross-origin; the back end's `CORS_ORIGINS` lists the Vercel URL). No Vercel rewrite: a chat turn is a long Server-Sent Events stream.
- `vercel.json`: Vite build (`npm ci`, `npm run build`, `dist/`), `index.html` for every path except `/assets/` (the SPA), hashed assets cached for a year, `redirect.html` never cached, security headers (`X-Frame-Options`, `frame-ancestors`, `nosniff`, referrer and permissions policies with the microphone allowed for this origin only, HSTS), and Vercel's own Git deployments off, so only tested commits reach production.
- **Content Security Policy**: the build writes it into `index.html` and `redirect.html` as a `<meta>` tag (`config/csp.ts`, plugin in `vite.config.ts`, production build only), because the back end's origin is known only at build time. The browser may connect only to this origin, the back end and `*.ciamlogin.com` (sign-in). A `VITE_API_BASE_URL` that is not an https URL (http only for localhost) stops the build.
- `npm run build` followed by `npm run preview` shows the production build with its CSP locally (the preview server proxies `/api` like the dev server).

## Layout

| Path | Purpose |
|---|---|
| `src/api/` | Types of the API (`types.ts`), client, endpoints (`api.ts`), errors, SSE parser |
| `src/auth/` | `AuthProvider`, `AuthGate` (sign-in screens), MSAL session, dev sign-in |
| `src/chat/` | `ChatProvider`, reducer, message list, messages (Markdown), question card, status line, input (with the microphone) |
| `src/speech/` | Dictation: `DictationProvider`, recording format and WAV conversion (`audio.ts`), inserting the text (`dictationText.ts`) |
| `src/panels/` | Side panel with the hotel and weather views |
| `src/memory/` | *My memory*, ending the conversation, the memory proposal |
| `src/i18n/` | Polish and English texts, the provider, plural forms |
| `src/notifications/` | Notifications (5 s) |
| `src/layout/` | Header and the app shell |
| `src/ui/` | Dialog, language switch, icons |
| `redirect.html`, `src/redirect.ts` | MSAL redirect bridge |
| `vercel.json`, `config/csp.ts` | Production on Vercel: headers, SPA fallback, Content Security Policy |

## Keep in sync with the back end

- `src/api/types.ts` ↔ the Pydantic models in `backend/app/schemas/` (requests, responses, stream events, panels, memory).
- `BACKEND_ERROR_CODES` in `src/api/types.ts` ↔ `ErrorCode` in `backend/app/core/errors.py`; every code needs a text in `pl.ts` and `en.ts`.
- `SpeechLanguage`, `SpeechConfig`, `TranscriptionResponse` (`src/api/types.ts`) ↔ `backend/app/schemas/speech.py` and `SUPPORTED_LOCALES` in `classes/speech_to_text_services.py`; the WAV format of `src/speech/audio.ts` (16 kHz, mono, 16-bit) ↔ `inspect_wav` there.
- `MAX_MESSAGE_CHARS` (`src/chat/Composer.tsx`) ↔ `MAX_MESSAGE_CHARS` of the back end; the 1,000-character answer limit (`QuestionCard.tsx`) ↔ `MAX_ANSWER_CHARS`.
- The warning codes in `warnings` of the translations ↔ `backend/app/services/reply_validation.py` and `PANEL_DATA_INVALID`.
- The preference fields (`src/memory/memoryFormat.ts`) ↔ `PROFILE_LABELS` in `classes/user_memory_services.py`.
