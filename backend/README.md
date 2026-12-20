# Travel Planner web back end (FastAPI)

The API behind the web app: a chat with the **concierge** (`conciergeAgent` and its four subagents in Azure AI Foundry), the user's **long-term memory** in Cosmos DB, **dictation** of messages in Polish and English with Azure AI Speech and **sign-in with Microsoft Entra External ID**. It reuses the code of the console chat `execution/concierge_agent.py` and the shared `classes/` and `utils/` of the repository root; the agents themselves are the ones already deployed in Foundry.

- [Run it locally](#run-it-locally)
- [How a chat turn works](#how-a-chat-turn-works)
- [Dictation (speech to text)](#dictation-speech-to-text)
- [Endpoints](#endpoints)
- [Errors](#errors)
- [Sign-in and registration](#sign-in-and-registration)
- [Validation of the agents' output](#validation-of-the-agents-output)
- [Tests](#tests)
- [Docker and deployment](#docker-and-deployment)
- [Dependencies](#dependencies)
- [Layout](#layout)
- [Limits and open items](#limits-and-open-items)

## Run it locally

Prerequisites: the project venv (`tutorials\`), `az login` in the Azure tenant, and the Azure resources from `resource_deployment.bicep` (azure_app_config.md).

```powershell
tutorials\Scripts\activate
pip install -r backend\requirements-dev.txt
copy backend\.env.example backend\.env      # set KEY_VAULT_URL; AUTH_DEV_BYPASS=true until the app registrations exist
cd backend
uvicorn app.main:create_app --factory --reload --port 8000
```

- `requirements-dev.txt` installs the lock, the exact versions of production (see [Dependencies](#dependencies)). It shares the `tutorials\` venv with the console scripts: the root `requirements.txt` pins the lock's `agent-framework-core` and `agent-framework-foundry`, so the two files fit together (change these two pins when the lock changes them). Do not install the meta package `agent-framework` there: it brings about 30 add-ons that the project does not use, and some exclude versions of the lock (for example `fastapi` and `httpx`).
- Swagger UI: http://localhost:8000/docs (development only). The OpenAPI document (`/openapi.json`) also holds the stream events (`StreamEvent`), so the front end can generate its TypeScript types from it.
- `GOOGLE_API_KEY` is optional: when it is not set, the back end reads the Key Vault secret `GOOGLE-API-KEY` at start-up (the hotel tool reads the environment variable).
- **Norton on this machine** intercepts HTTPS: start uvicorn with both `$env:REQUESTS_CA_BUNDLE` (Key Vault, Cosmos DB: `requests`) and `$env:SSL_CERT_FILE` (the agents' OpenAI client: `httpx`) set to `C:\ProgramData\Norton\Antivirus\wscert.pem`, or the calls fail with `CERTIFICATE_VERIFY_FAILED`. Without `SSL_CERT_FILE` the app starts and `/health/ready` is OK, but every chat turn fails. In one PowerShell line:
  `$env:SSL_CERT_FILE='C:\ProgramData\Norton\Antivirus\wscert.pem'; $env:REQUESTS_CA_BUNDLE=$env:SSL_CERT_FILE; $env:APP_ENV='development'; $env:AUTH_DEV_BYPASS='true'; $env:KEY_VAULT_URL='https://aiagent-travel9871v6-kv.vault.azure.net/'; uvicorn app.main:create_app --factory --port 8000`
- Without Azure (no `az login`) the app still starts: `/health/live` answers, everything else answers `503 SERVICE_UNAVAILABLE`, and the next request after 30 s tries again.

## How a chat turn works

```
POST /api/v1/conversations                       -> conversation_id (loads the user's memory note)
POST /api/v1/conversations/{id}/messages         -> text/event-stream of the turn
     turn_started, status(scope_check), status(thinking),
     status(specialist_started: hotel) ... question ... panel(hotels) ... status(specialist_finished),
     reply, done
POST /api/v1/conversations/{id}/questions/{qid}/answer   (while the stream is open)
POST /api/v1/conversations/{id}/end              -> memory proposal
POST /api/v1/memory/proposals/{pid}/accept       -> saved
```

Per message, as in the console chat: **scope guard** (`ScopeGuard.check(message, previous_reply)`) → `conciergeAgent.run(add_todays_date(message), session)` → **reply validation** → `reply` event. The concierge keeps one `AgentSession` per conversation (history stored by the service), the memory note goes with the first message only (`UserMemoryProvider`), and the subagents run as tools of the concierge (`as_tool()`).

- **`ask_user` for the web** (`app/services/ask_user.py`): a subagent's question becomes a `question` event and the subagent waits (async, so nothing else blocks) until the browser answers, for at most `QUESTION_TIMEOUT_SECONDS` (180 s; then it is skipped, as Enter in the console). Several questions can be open at once; each has its own ID. The questions and answers go to the memory extraction, as in the console. `QuestionGuard` (`utils/agent_middleware.py`, one per conversation) lets at most `specialist_questions.max_per_message` questions of `config.yaml` (3) through for one message, only real questions and only one at a time per subagent run; the other calls are skipped and never reach the browser.
- **Side panels** (`panel` events): the weather and hotel data come from what the local tools returned (`PanelCollector`, a function middleware on the subagents), validated, not from the concierge's text. The `reply` event repeats all panels of the turn and marks the hotels the reply names as `recommended`.
- **Reconnect**: a turn runs as a background task and writes its events into a log. A dropped connection (a phone switching networks) does not stop it: `GET .../turns/{turn_id}/events?after=<last id>` continues the stream. `POST .../turns/{turn_id}/cancel` stops it.
- **End of a conversation**: `POST .../end` saves the answered turns for fine-tuning and lets `gpt-5-mini` propose profile updates and trips (`MemoryExtractor`). Nothing is saved until the user accepts (`accept`, optionally only some trips) or rejects (`DELETE .../proposals/{pid}`). `DELETE /conversations/{id}` closes without saving. A conversation idle for 60 minutes is ended and its turns are saved for fine-tuning, without a memory proposal.

Stream format: `id: <n>`, `event: <type>`, `data: <JSON>`, and a `: keep-alive` comment every 15 s. Read it with `fetch()` and a stream reader (EventSource cannot send the `Authorization` header). `done` is always the last event.

## Dictation (speech to text)

The user can dictate a message instead of typing it. The browser records the microphone and sends the recording here; the back end has it transcribed by **Azure AI Speech** and returns the text. The front end puts the text into the message box, where the user can correct it before sending it, so the text reaches the scope guard and the concierge like a typed message. The audio is not stored and its text is not logged (only language, length and latency).

```
GET  /api/v1/speech/config                          -> {"enabled": true, "languages": ["pl-PL", "en-US"], "max_audio_seconds": 60, "sample_rate": 16000}
POST /api/v1/speech/transcriptions?language=pl-PL   body: audio/wav  -> {"text": "...", "language": "pl-PL", "duration_seconds": 4.2}
```

- **Two languages**, `pl-PL` and `en-US`: the front end sends the language of its PL | EN switch. The Speech API takes one language per request and does not detect it, so English spoken with `pl-PL` comes back as poor Polish-looking text.
- **API**: the REST API for short audio (`classes/speech_to_text_services.py`, `SpeechToTextService`, plain `requests`, no Speech SDK in the image). Fast transcription would take the browser's WebM/Opus directly, but it is not offered in `switzerlandnorth` (the region of the Speech resource) or on the free tier F0. The REST API takes **WAV, PCM 16-bit, 16 kHz, mono, at most 60 s** and returns only the final text, so the browser converts its recording to that format (`frontend/src/speech/audio.ts`) and the back end checks the header (`inspect_wav`) before it calls Azure.
- **Key and region**: the Key Vault secrets `SPEECH-KEY` and `SPEECH-REGION` (`resource_deployment.bicep`), read once at start-up. Dictation is optional: without the secrets, or with `SPEECH_TO_TEXT_ENABLED=false`, the back end starts, `/speech/config` answers `enabled: false` and the front end shows no microphone.
- **Limits** (`app/core/settings.py`): `MAX_AUDIO_SECONDS` (60, the API's maximum; the body is capped at the matching WAV size), `TRANSCRIPTIONS_PER_MINUTE` per user (6), `SPEECH_MAX_CONCURRENT` (1: the free tier serves one request at a time, a second one gets HTTP 429), `SPEECH_QUEUE_SECONDS` (15: how long a request waits for a free slot before `SPEECH_BUSY`), `SPEECH_TIMEOUT_SECONDS` (30, per call to Azure). Raise `SPEECH_MAX_CONCURRENT` on the paid tier S0.
- Checked live on 2026-12-09 (F0, `switzerlandnorth`): a 16 s Polish and a 13 s English request came back complete in about 3 s each.

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /health/live`, `GET /health/ready` | Probes (ready = Azure services created) |
| `GET /api/v1/auth/config` | Public MSAL configuration for the front end: authority, tenant, SPA client ID, API scope |
| `POST /api/v1/auth/session` | After every sign-in: creates the profile on the first call (registration), records the visit later |
| `GET /api/v1/auth/me` | The signed-in user (from the token) |
| `POST /api/v1/conversations` | Open a conversation (at most 3 per user) |
| `GET /api/v1/conversations/{id}` | State: turns, busy, current turn, open questions |
| `POST /api/v1/conversations/{id}/messages` | Send a message; streams the turn |
| `GET /api/v1/conversations/{id}/turns/{turn_id}/events?after=N` | Reconnect to the turn's stream |
| `POST /api/v1/conversations/{id}/turns/{turn_id}/cancel` | Stop the running turn |
| `POST /api/v1/conversations/{id}/questions/{question_id}/answer` | Answer (`{"answer": "..."}`) or skip (`{"answer": null}`) a subagent's question |
| `POST /api/v1/conversations/{id}/end` | Save and get the memory proposal |
| `DELETE /api/v1/conversations/{id}` | Close without saving |
| `GET /api/v1/memory` | Everything saved about the user (`/memory`) |
| `DELETE /api/v1/memory/trips/{trip_id}` | Delete one trip (`/forget <n>`) |
| `DELETE /api/v1/memory/preferences` | Delete the preferences (`/forget profile`) |
| `DELETE /api/v1/memory?confirm=true` | Delete everything (`/forget all`); without `confirm=true`: `400 CONFIRMATION_REQUIRED` |
| `POST /api/v1/memory/proposals/{id}/accept` | Save the proposal (`{"include_profile": true, "trip_indexes": [0]}`; `null` = all trips) |
| `DELETE /api/v1/memory/proposals/{id}` | Reject the proposal |
| `GET /api/v1/speech/config` | Is dictation available, its languages and limits |
| `POST /api/v1/speech/transcriptions?language=pl-PL\|en-US` | Transcribe a recording (`audio/wav` body, PCM 16-bit, 16 kHz, mono, ≤ 60 s) |

A memory change returns `applies_from_next_conversation: true` when an open conversation already got the note: the service keeps it in the stored conversation, as in the console chat.

## Errors

Every error, as a JSON response or as an `error` event of a stream, has one shape:

```json
{"error": {"code": "CONVERSATION_BUSY", "message": "The concierge is still answering your previous message.",
           "request_id": "2f0c...", "details": null}}
```

- `code` is stable; the front end translates it (Polish / English) and shows it for 5 seconds. `message` is an English fallback. `request_id` is also the `X-Request-ID` header and is in every log line of the request (and of the turn it started).
- Errors before a turn starts (validation, rate limit, busy) are HTTP errors; errors during a turn are `error` events followed by `done` with `status: "failed"`.
- No internal detail reaches the client: unexpected exceptions become `500 INTERNAL_ERROR` (or `AGENT_FAILED` in a turn) with a generic message. `EXPOSE_ERROR_DETAILS=true` adds the exception type in development; it is refused in production.
- The 500 response is built inside the CORS middleware, so the browser can read it.

| Code | HTTP | When |
|---|---|---|
| `VALIDATION_ERROR` | 422 / 400 | Invalid body, path or query; `details` lists the fields (the input is not echoed back) |
| `AUTH_REQUIRED`, `AUTH_INVALID_TOKEN`, `AUTH_TOKEN_EXPIRED` | 401 | No token, invalid token, expired token (the front end gets a new one silently and retries) |
| `AUTH_INSUFFICIENT_SCOPE`, `AUTH_FORBIDDEN` | 403 | Token without `access_as_user`; missing app role |
| `AUTH_NOT_CONFIGURED`, `AUTH_PROVIDER_UNAVAILABLE` | 503 | API app registration not configured; signing keys not reachable |
| `CONVERSATION_NOT_FOUND`, `TURN_NOT_FOUND`, `QUESTION_NOT_FOUND`, `TRIP_NOT_FOUND`, `PROPOSAL_NOT_FOUND`, `NOT_FOUND` | 404 | Also for items of another user, so their existence is not revealed |
| `CONVERSATION_BUSY`, `CONVERSATION_LIMIT` | 409 | A turn is running; too many open conversations |
| `RATE_LIMITED` | 429 | More than 10 messages a minute (`Retry-After` header) |
| `CONFIRMATION_REQUIRED` | 400 | `forget all` without `confirm=true` |
| `CONTENT_FILTERED` | 422 / event | The content filter blocked the input (scope guard, concierge or a subagent); `details` names the categories |
| `AGENT_REPLY_BLOCKED`, `AGENT_EMPTY_REPLY`, `AGENT_INVALID_REPLY`, `AGENT_TIMEOUT`, `AGENT_FAILED` | event | The concierge's reply was refused or filtered, empty, unusable, took longer than 10 minutes, or the run failed |
| `MEMORY_UNAVAILABLE`, `SERVICE_UNAVAILABLE`, `INTERNAL_ERROR` | 503 / 500 | Cosmos DB or Azure not reachable; unexpected error |
| `SPEECH_NOT_CONFIGURED` | 503 | Dictation is off or the Speech secrets are missing |
| `SPEECH_AUDIO_INVALID` | 415 / 422 | Not `audio/wav`, or not WAV PCM 16-bit, 16 kHz, mono, or empty |
| `SPEECH_AUDIO_TOO_LONG` | 413 | Longer than `MAX_AUDIO_SECONDS` (or a larger body) |
| `SPEECH_NO_MATCH` | 422 | No speech was recognized (silence, noise) |
| `SPEECH_BUSY` | 429 | Too many recordings a minute, no free slot within `SPEECH_QUEUE_SECONDS`, or Azure throttled (`Retry-After` header) |
| `SPEECH_UNAVAILABLE` | 503 | Azure AI Speech failed or did not answer |

## Sign-in and registration

Sign-up and sign-in happen on the hosted pages of the External ID tenant `travelplannercustomers.onmicrosoft.com` (user flow `travel-planner-last-flow`, e-mail and password). The front end starts them with MSAL.js (`loginRedirect`; `prompt: "create"` opens the sign-up page directly) and sends the access token for `api://<API client ID>/access_as_user` as `Authorization: Bearer ...`. The back end never sees a password.

The back end (`app/auth/token_validator.py`) checks the RS256 signature with the tenant's keys (`https://travelplannercustomers.ciamlogin.com/<tenant ID>/discovery/v2.0/keys`, cached), the issuer `https://<tenant ID>.ciamlogin.com/<tenant ID>/v2.0`, the tenant ID, the audience (the API client ID or `api://<client ID>`), expiry with 60 s leeway and the scope `access_as_user`. The user's key is the `oid` claim, the same as in the console chat, so users and their memory carry over. `oid` is taken only from the validated token, never from a request. The `roles` claim (`Manager`, `Traveler`) is available to `require_roles()`.

After every sign-in the front end calls `POST /api/v1/auth/session`: the first call creates the profile in Cosmos DB (`UserMemoryStore.sign_in`, `is_new_user: true`), later calls record the visit, which keeps the profile's 365-day TTL running.

### Set up the app registrations (Entra admin center, once)

They do not exist yet (azure_app_config.md, section 11). Until then every protected endpoint answers `503 AUTH_NOT_CONFIGURED`; for local work set `AUTH_DEV_BYPASS=true` (development only), and the back end accepts the header `X-Dev-User: <name>` (user ID `dev-<name>`; its memory goes to the real containers under that partition key).

1. In the [Entra admin center](https://entra.microsoft.com), switch to the tenant **travelplannercustomers**.
2. **App registrations > New registration** `travel-planner-api`, accounts in this organizational directory only, no redirect URI.
   - **Expose an API**: set the Application ID URI (`api://<client ID>`), add the scope `access_as_user` (who can consent: admins only).
   - **Manifest**: `"requestedAccessTokenVersion": 2` (in `api`), so the tokens have the v2.0 issuer the back end checks.
   - **App roles**: `Manager` and `Traveler` (allowed member types: users/groups).
3. **New registration** `travel-planner-web`, platform **Single-page application**, redirect URI `http://localhost:5173/redirect.html` (later also `https://<project>.vercel.app/redirect.html`). It is the MSAL v5 redirect bridge page of the front end (`frontend/README.md`, "Sign-in"); the URI must match exactly, including the path. The same URI serves as the post-logout redirect.
   - **API permissions**: *My APIs* > `travel-planner-api` > `access_as_user`; Microsoft Graph `openid`, `offline_access`. Then **Grant admin consent** (customers cannot consent in an external tenant).
4. **External Identities > User flows > travel-planner-last-flow > Applications**: add `travel-planner-web`, or its sign-in page offers no sign-up.
5. **Enterprise applications > travel-planner-api > Users and groups**: assign the app roles.
6. Give the back end the two client IDs: either the environment variables `ENTRA_API_CLIENT_ID` and `ENTRA_SPA_CLIENT_ID`, or the Key Vault secrets `ENTRA-API-CLIENT-ID` and `ENTRA-SPA-CLIENT-ID` (read when the variables are empty; a missing one is asked again after a minute). Then turn `AUTH_DEV_BYPASS` off.

### Optional: sign-in with Google

Google becomes a button on the hosted sign-in page next to e-mail and password. Nothing changes in the code, the CSP or the app registrations: the hosted page talks to Google, and the back end still gets an External ID access token with `oid` (it needs only `oid` and `tid`; `name` and the user name are optional). Free on both sides: Google charges nothing for sign-in, External ID counts the user as one monthly active user. Source: Microsoft Learn, [Add Google as an identity provider](https://learn.microsoft.com/entra/external-id/customers/how-to-google-federation-customers) and [Add an identity provider to a user flow](https://learn.microsoft.com/entra/external-id/customers/how-to-add-identity-provider-to-user-flow-customers).

**A. Google Cloud console** ([console.cloud.google.com](https://console.cloud.google.com), with your Google account)

1. Project list (top left) → **New Project**, e.g. `travel-planner-sign-in` → **Create**, then select it.
2. **APIs & Services → OAuth consent screen** (in the newer console: **Google Auth Platform**, pages *Branding*, *Audience*, *Clients*):
   - app name `Travel Planner`, user support e-mail;
   - user type / audience **External**;
   - **Authorized domains**: `ciamlogin.com` and `microsoftonline.com`;
   - developer contact e-mail → **Save and Continue**. Add no scopes: the default `openid`, `email` and `profile` need no review by Google.
3. **Publish** the app (*Audience* → *Publishing status* → **In production**). In *Testing* only the test users you list (at most 100) can sign in. Do not upload a logo unless you need one: it can start Google's verification.
4. **Credentials** (or *Clients*) → **Create credentials → OAuth client ID** → application type **Web application**, name `Microsoft Entra External ID`, and these **Authorized redirect URIs** (tenant ID `488675e0-3165-4a5e-b342-a3b2d327581b`, subdomain `travelplannercustomers`):
   ```
   https://login.microsoftonline.com
   https://login.microsoftonline.com/te/488675e0-3165-4a5e-b342-a3b2d327581b/oauth2/authresp
   https://login.microsoftonline.com/te/travelplannercustomers.onmicrosoft.com/oauth2/authresp
   https://488675e0-3165-4a5e-b342-a3b2d327581b.ciamlogin.com/488675e0-3165-4a5e-b342-a3b2d327581b/federation/oidc/accounts.google.com
   https://488675e0-3165-4a5e-b342-a3b2d327581b.ciamlogin.com/travelplannercustomers.onmicrosoft.com/federation/oidc/accounts.google.com
   https://travelplannercustomers.ciamlogin.com/488675e0-3165-4a5e-b342-a3b2d327581b/federation/oauth2
   https://travelplannercustomers.ciamlogin.com/travelplannercustomers.onmicrosoft.com/federation/oauth2
   ```
5. **Create**, then copy the **Client ID** and the **Client secret** (the newer console shows the secret only once: copy it or download the JSON). The secret goes only into Entra (step 6), never into this repository or Key Vault.

**B. Entra admin center** ([entra.microsoft.com](https://entra.microsoft.com), tenant **travelplannercustomers**, at least *External Identity Provider Administrator*)

6. **Entra ID → External Identities → All identity providers** → tab **Built-in** → **Google → Configure**: name `Google`, the client ID and the client secret → **Save**.
7. **External Identities → User flows → travel-planner-last-flow → Identity providers** → under *Other Identity Providers* tick **Google** → **Save**.

**C. Check**

8. **User flows → travel-planner-last-flow → Run user flow** (or the console chat `python execution/concierge_agent.py`, which uses the same flow; later the web app): the page shows *Sign in with Google*; sign up with a Google account and check that the sign-in completes (a new user appears under **Users** in the tenant, with Google as its identity).

Notes:
- **No account linking**: External ID user flows do not merge a Google account with an existing e-mail + password account of the same address. Such a user is asked to sign in with the password, so people who registered with e-mail keep using it (their memory stays under that account's `oid`).
- The change affects new users only; existing users keep their method.
- The same user flow serves the console app `travel-planner-console`, so the console chat gets the Google button too.
- Optional later: `domain_hint=google` in MSAL's `extraQueryParameters` skips the Microsoft page and opens Google directly (a code change in `frontend/src/auth/msalSession.ts`).

## Validation of the agents' output

- **The concierge's reply** (`app/services/reply_validation.py`): a reply the model refused or the content filter cut (`BlockedReplyMonitor`, one per conversation) → `AGENT_REPLY_BLOCKED`; empty → `AGENT_EMPTY_REPLY`; not text or longer than 20,000 characters → `AGENT_INVALID_REPLY`. Control characters are removed. Warnings that do not stop the reply: `WORD_LIMIT_EXCEEDED` (over `evaluation.max_answer_words.concierge`), `REPLY_TRUNCATED` (output limit). The scope guard's refusal sentence makes the reply `kind: "out_of_scope"`. A failed or refused reply is not saved, as in the console chat.
- **Tool data for the panels** (`app/schemas/panels.py`): the weather and hotel results are validated with Pydantic (types, ranges such as rating 0–5 and precipitation probability 0–100, capped texts and lists). A hotel that does not validate is left out; a result that does not validate gives no panel and the warning `PANEL_DATA_INVALID`; the agent still gets the tool's result unchanged. Links are kept only when they are absolute `http(s)` URLs, so a `javascript:` link can never reach the page.
- **Memory proposals**: the structured output `MemoryProposal` of `MemoryExtractor` plus its `clean_proposal()`; the API reuses its models (`ProfileUpdates`, `TripMemory`).
- **Requests**: strict models (`extra="forbid"`), UUID path parameters, message ≤ 4,000 characters, answer ≤ 1,000, control characters removed, trip indexes checked.

## Tests

Offline: fake Azure services and a fake concierge (`tests/fakes.py`), no model calls, no costs. Two tests run a real uvicorn server in a thread, because `TestClient` buffers a streaming response.

```powershell
cd backend
python -m pytest
```

They cover the error envelope and request IDs, CORS (also on a 500), readiness without Azure, token validation (signature, issuer, audience, tenant, expiry, scope, `HS256`), the dev bypass, a whole turn with its events, the scope guard with the previous reply, the panels and hotel marking, every turn error, a subagent question answered from the browser and one that expires, busy/cancel/reconnect, limits, ending with a proposal and accepting it, the memory endpoints and the idle sweep, and dictation (`tests/test_speech.py`: the WAV check, the call to the REST API with a fake session, both languages, every error code, the limits and the one-at-a-time queue; `FakeSpeechToText` in `tests/fakes.py`).

## Docker and deployment

```powershell
# from the repository root: the image needs classes/, utils/ and config.yaml (.dockerignore keeps the rest out)
docker build -f backend/Dockerfile -t travel-planner-backend .
docker run -p 8000:8000 -e KEY_VAULT_URL=... -e CORS_ORIGINS='["http://localhost:5173"]' travel-planner-backend
```

The image installs `backend/requirements.txt`, the lock (see [Dependencies](#dependencies)). The image runs as a non-root user, one uvicorn worker, with `--proxy-headers --forwarded-allow-ips "*"` (the client address comes from the reverse proxy; the container publishes no port, so only the proxy reaches it).

Production (`../deploy/README.md`): GitHub Actions tests and builds the image on every push to the branch `deploy`, pushes it to GHCR and runs it on the Oracle VM behind the Caddy of language-tutor, as **one container** (see below). `deploy/deploy.sh` waits for `/health/live` and `/health/ready` and goes back to the previous image if they fail. The VM is outside Azure, so instead of a managed identity the back end uses a service principal (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, picked up by `DefaultAzureCredential`) with *Key Vault Secrets User*, the Cosmos DB data-plane role *Cosmos DB Built-in Data Contributor* and *Foundry User*. Environment: `KEY_VAULT_URL`, `CORS_ORIGINS` (the Vercel URL), optionally the two client IDs (`deploy/.env.example`); the image sets `APP_ENV=production`.

## Dependencies

| File | What it holds |
|---|---|
| `requirements.in` | The back end's direct dependencies with the version ranges the code supports: the packages of the root `requirements.txt` that `classes/` and `utils/` import (no AI Search or management SDKs; dictation calls the Speech REST API with `requests`) and the web API. Change dependencies here. |
| `requirements.txt` | The lock generated from `requirements.in`: every package of the image (95) with its exact version. The Dockerfile installs it, and so do the tests in GitHub Actions through `requirements-dev.txt`. |
| `requirements-dev.txt` | The lock plus pytest and its dependencies, pinned too. |

Every build therefore installs what was tested: a new release on PyPI (Agent Framework is still in preview) changes nothing until the lock changes. The first lock holds the packages of the image deployed on 2026-12-20, read from that build's log.

To change the lock, use [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv` or `pip install uv`), from the repository root:

```powershell
# after a change to requirements.in: the other packages keep their versions
uv pip compile backend/requirements.in --universal --python-version 3.13 -o backend/requirements.txt
# one package (and what it needs) to its newest version allowed by requirements.in
uv pip compile backend/requirements.in --universal --python-version 3.13 -o backend/requirements.txt --upgrade-package agent-framework-foundry
# every package
uv pip compile backend/requirements.in --universal --python-version 3.13 -o backend/requirements.txt --upgrade
```

`--universal` writes one file for every platform, with environment markers: the image on Linux arm64, the tests on Linux x86-64 and local work on Windows (`uvloop` has `sys_platform != "win32"`). Then install it (`pip install -r backend/requirements-dev.txt`), run the tests and commit `requirements.in` and `requirements.txt` together; a push to `deploy` builds the image from the new lock. On Windows pip also installs the few packages only Windows needs (such as `colorama` for pytest) unpinned; the image does not use them. The base image `python:3.13-slim` is not pinned to a digest, so a rebuild takes the newest Python 3.13 patch release.

## Layout

| Path | Purpose |
|---|---|
| `app/main.py` | `create_app()`: lifespan, middleware, exception handlers, routers |
| `app/core/` | Settings (`settings.py`), error codes and exceptions (`errors.py`), exception handlers, request-ID / security-header middleware, logging, rate limiter |
| `app/auth/` | Token validation, the client-ID lookup, `CurrentUser` and `require_roles` |
| `app/schemas/` | Request, response and stream-event models; panel validation |
| `app/services/concierge_factory.py` | The concierge and its four subagents: `create_agents()` of the console chat for the web |
| `app/services/ask_user.py` | The web `ask_user` tool and the question broker |
| `app/services/conversation.py` | State of one conversation, the turn event log, `PanelCollector` and `DelegationTracker` |
| `app/services/chat_turn.py` | One turn: scope guard, concierge, validation, events |
| `app/services/conversation_manager.py` | Open conversations, turns, end, idle sweep, memory refresh |
| `app/services/memory_service.py`, `proposals.py` | Memory endpoints on `UserMemoryStore`; pending proposals |
| `app/services/dictation.py` | `DictationService`: rate limit, the one-at-a-time queue and the error codes around `SpeechToTextService` (`classes/speech_to_text_services.py`) |
| `app/services/azure_services.py`, `registry.py` | Azure clients (Key Vault, Cosmos DB, scope guard, extraction, Speech, shared `AIProjectClient`, tracing) and their lazy, retrying registry |
| `app/api/` | Routes (`health.py`, `v1/auth.py`, `v1/conversations.py`, `v1/memory.py`, `v1/speech.py`) and the SSE response |
| `tests/` | Offline tests |
| `requirements.in`, `requirements.txt`, `requirements-dev.txt` | Direct dependencies, the lock, the lock plus the test tools ([Dependencies](#dependencies)) |

## Limits and open items

- **One replica.** Conversations (agent objects, the `AgentSession`, open questions, the running turn) and pending proposals live in the process. `AgentSession.to_dict()` / `from_dict()` would allow storing sessions in Cosmos DB later; the open questions and the running turn would then need sticky sessions or a shared channel. A restart ends the open conversations (their turns are saved for fine-tuning at shutdown when Azure is reachable).
- The rate limiter (10 messages a minute per user) is per process too, and so are the dictation limits.
- **Dictation on the free tier F0**: one request at a time (others wait up to 15 s, then `SPEECH_BUSY`) and a monthly allowance of free audio hours; when it is used up, Azure refuses and the user sees `SPEECH_UNAVAILABLE` (set `SPEECH_TO_TEXT_ENABLED=false` to hide the microphone). No language detection: the user picks the language with the PL | EN switch.
- Not done yet: the app registrations (steps above), the service principal for the VM and the first deployment (`../deploy/README.md`, "One-time set-up").
- Not run against the models yet: a full chat turn with the real concierge (the tests use a fake one). Start-up against Azure (Key Vault, Cosmos DB, tracing) and `GET /api/v1/memory` were checked.
