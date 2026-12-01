# Travel Planner web front end (React + TypeScript + Vite)

A single-page app for the concierge: the chat in the middle, the hotels and weather the specialists found beside it, a Polish and an English interface, and sign-in with Microsoft Entra External ID. It talks only to the FastAPI back end (`../backend`).

- [Run it locally](#run-it-locally)
- [What the user sees](#what-the-user-sees)
- [How it works](#how-it-works)
- [Errors](#errors)
- [Languages](#languages)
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
- **Chat**: example requests to start with (a click puts one into the input), the user's messages and the concierge's replies (Markdown: headings, lists, tables, links). While the concierge works, a status line shows the stage (scope check, planning) and which specialists are working. *Stop* ends the turn.
- **Questions of the specialists**: a card with the question, an answer field, *Answer* / *Skip* and the time left (180 s); an answered, skipped or expired question stays in the conversation.
- **Hotels and weather**: a side panel with two tabs. Hotel cards (the ones the concierge recommends first, with a badge; rating, reviews, price level, address, summary, features, reviews, website and Google Maps links) and daily forecasts (date, conditions, max/min temperature, precipitation, wind, feels-like, sunrise and sunset). The data comes from the tools, validated by the back end.
- **End the conversation**: *End and propose* saves it and shows what the concierge proposes to remember (preferences and trips, each with a checkbox); *End without saving* discards it.
- **My memory**: everything saved about the user (preferences, trips, number of conversations saved for training); delete a trip, the preferences or everything, each with a confirmation.

## How it works

- **API client** (`src/api/client.ts`): adds the authentication headers to every request, retries once with a new token after `AUTH_TOKEN_EXPIRED`, turns every failure (also a network error or a non-JSON proxy page) into an `ApiError` with the back end's error shape.
- **Chat stream** (`src/api/sse.ts`): a turn's events come as Server-Sent Events over `fetch()` (EventSource cannot send the `Authorization` header). The parser follows the WHATWG rules (chunks split anywhere, `\r\n`, comments, multi-line data). The sequence number of each event is kept.
- **Chat state** (`src/chat/chatReducer.ts`, a pure reducer) and **ChatProvider** (`src/chat/ChatProvider.tsx`): opens the conversation with the first message, sends messages, applies the events, resumes a dropped stream from the last event (up to 5 attempts with back-off), stops turns, answers questions, ends the conversation. The open conversation is kept in `sessionStorage` (per user), so a reload continues it, including a turn that went on during the reload.
- **State in providers**: `I18nProvider` (language), `ToastProvider` (notifications), `AuthProvider` (who is signed in, the API client), `ChatProvider` (the conversation). Components use their `state` and `actions` only.
- **Bundles**: MSAL is loaded only when sign-in is configured, react-markdown with the first reply; the main bundle is about 90 kB gzip.

## Errors

Every error is shown for **5 seconds** in a notification at the top right (top on phones), with a close button and the request ID (`X-Request-ID`, also in the back end's logs):

- errors of the API (`{"error": {code, message, request_id}}`) and the `error` events of a chat stream, translated by their `code` (`src/i18n/*.ts`, `errors`); an unknown code shows the back end's English message;
- errors of the front end itself: `NETWORK_ERROR`, `STREAM_INTERRUPTED`, `SIGN_IN_FAILED`, `UNKNOWN_ERROR`.

A message whose turn failed is marked *Not sent* with *Send again*. The notifications are a popover in the browser's top layer, so they also show above an open dialog. Non-fatal findings of the back end's reply validation (`WORD_LIMIT_EXCEEDED`, `REPLY_TRUNCATED`, `PANEL_DATA_INVALID`) are a small note under the reply.

## Languages

Polish and English, switched with **PL | EN** in the header (also on the sign-in screen). The texts are TypeScript objects: `src/i18n/pl.ts` and `src/i18n/en.ts`; `en` has the type of `pl`, so a missing or extra key is a compile error, and every error code must have a text (`satisfies Record<ErrorCode, string>`). Plural forms use `Intl.PluralRules` (1 hotel, 2 hotele, 5 hoteli); dates and numbers use the language's locale. The choice is remembered (`localStorage`); the first visit follows the browser's language. The concierge answers in the language the user writes in; the interface language does not change that. The scope guard's refusal is shown in the interface language (`kind: "out_of_scope"`).

## Responsive layout and accessibility

| Width | Layout |
|---|---|
| ≥ 1024 px | Chat and the side panel next to each other (400 px, 440 px from 1440 px) |
| 640–1023 px | Chat full width; the panel is a drawer from the right (header button with a badge for new data) |
| < 640 px | Panel and dialogs are bottom sheets; header icons only; the send button is an icon |

`100dvh` and safe-area insets (notches, home indicator), touch targets of at least 40 px, 16 px text in the inputs (no zoom on iOS), no horizontal scrolling (checked at 375, 768 and 1024 px). Light and dark theme follow the system. Native `<dialog>` (focus stays inside, Esc closes), a skip link to the input, `role="log"` for the messages and `role="status"` for the turn's stage, `role="alert"` for errors, tabs with arrow keys, visible focus, `prefers-reduced-motion`.

## Sign-in

`AuthProvider` asks `GET /api/v1/auth/config`:

- `dev_bypass: true`: a test user name, sent as `X-Dev-User` (development only).
- `enabled: true`: MSAL.js v5 (`src/auth/msalSession.ts`) with the authority `https://travelplannercustomers.ciamlogin.com/` and the SPA client ID. *Sign in* and *Create an account* (`prompt: "create"`) redirect to the user flow's hosted pages; tokens for `api://<API client ID>/access_as_user` are cached in `localStorage` (encrypted by MSAL) and renewed silently.
- neither: a "sign-in is not configured yet" screen.

MSAL v5 returns every answer of the identity provider through a **redirect bridge** page: `redirect.html` (built as a second Vite entry, script `src/redirect.ts`). It is the redirect URI to register on the `travel-planner-web` app registration (platform *Single-page application*): `http://localhost:5173/redirect.html` for development and `https://<project>.vercel.app/redirect.html` in production. It must be served from this origin, without a `Cross-Origin-Opener-Policy` header and with `Cache-Control: no-store` (`vercel.json` does both).

## Tests and checks

```powershell
npm test             # Vitest + Testing Library (jsdom): 37 tests
npm run lint         # ESLint with the React Hooks / React Compiler rules
npm run typecheck    # tsc -b
npm run build        # production build to dist/
```

The tests cover the stream parser (split chunks, `\r\n`, multi-byte characters), the API client (headers, error shape, token renewal, public endpoints, network errors), the chat reducer (a whole turn, errors and resend, questions, cancel, expired conversation, replayed events), the translations (same keys, every error code, Polish plurals), the notifications (translated, request ID, gone after 5 s, closable), the question card and the Content Security Policy (`config/csp.test.ts`).

## Production (Vercel)

Vercel serves the static build; no container. GitHub Actions deploys it on every push to the branch `deploy` that changes `frontend/` (`../.github/workflows/frontend.yml`, set-up in `../deploy/README.md`):

```powershell
# what the workflow runs, from frontend/ (VITE_API_BASE_URL = the repository variable API_URL)
vercel pull --yes --environment=production
$env:VITE_API_BASE_URL = "https://<API_DOMAIN>"; vercel build --prod
vercel deploy --prebuilt --prod
```

- The browser calls the back end directly at `VITE_API_BASE_URL` (cross-origin; the back end's `CORS_ORIGINS` lists the Vercel URL). No Vercel rewrite: a chat turn is a long Server-Sent Events stream.
- `vercel.json`: Vite build (`npm ci`, `npm run build`, `dist/`), `index.html` for every path except `/assets/` (the SPA), hashed assets cached for a year, `redirect.html` never cached, security headers (`X-Frame-Options`, `frame-ancestors`, `nosniff`, referrer and permissions policies, HSTS), and Vercel's own Git deployments off, so only tested commits reach production.
- **Content Security Policy**: the build writes it into `index.html` and `redirect.html` as a `<meta>` tag (`config/csp.ts`, plugin in `vite.config.ts`, production build only), because the back end's origin is known only at build time. The browser may connect only to this origin, the back end and `*.ciamlogin.com` (sign-in). A `VITE_API_BASE_URL` that is not an https URL (http only for localhost) stops the build.
- `npm run build` followed by `npm run preview` shows the production build with its CSP locally (the preview server proxies `/api` like the dev server).

## Layout

| Path | Purpose |
|---|---|
| `src/api/` | Types of the API (`types.ts`), client, endpoints (`api.ts`), errors, SSE parser |
| `src/auth/` | `AuthProvider`, `AuthGate` (sign-in screens), MSAL session, dev sign-in |
| `src/chat/` | `ChatProvider`, reducer, message list, messages (Markdown), question card, status line, input |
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
- `MAX_MESSAGE_CHARS` (`src/chat/Composer.tsx`) ↔ `MAX_MESSAGE_CHARS` of the back end; the 1,000-character answer limit (`QuestionCard.tsx`) ↔ `MAX_ANSWER_CHARS`.
- The warning codes in `warnings` of the translations ↔ `backend/app/services/reply_validation.py` and `PANEL_DATA_INVALID`.
- The preference fields (`src/memory/memoryFormat.ts`) ↔ `PROFILE_LABELS` in `classes/user_memory_services.py`.
