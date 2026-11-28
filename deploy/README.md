# Deployment of the web app

The front end runs on **Vercel** (Hobby plan) and the back end on the **Oracle Cloud** ARM VM that already hosts language-tutor, behind **that project's Caddy** (HTTPS). GitHub Actions tests every push and pull request to the branch `deploy` and deploys `deploy` once the tests pass.

```
 browser ──► https://<project>.vercel.app                 front end (static Vite build, Vercel)
    │
    ├──────► https://<API_DOMAIN>/api/v1/...              Oracle VM, Caddy of language-tutor :443
    │          ├─ <language-tutor's API_DOMAIN> ──► backend:8000                (language-tutor)
    │          └─ <API_DOMAIN> ──────────────────► travel-planner-backend:8000  (this repo, Docker)
    │                                                └─► Key Vault, Cosmos DB, Foundry, Google, Visual Crossing
    └──────► https://travelplannercustomers.ciamlogin.com sign-in (Entra External ID)

 git push deploy ──► GitHub Actions
                     ├─ Backend:  pytest ──► docker build (arm64) ──► GHCR ──► SSH: deploy.sh ──► /health/ready
                     └─ Frontend: lint + tsc + vitest + build ──► vercel build + deploy --prod
```

Each workflow runs only when its part of the repository changed: `backend/`, `classes/`, `utils/`, `config.yaml`, `deploy/` for the back end, `frontend/` for the front end. To deploy without a change: **Actions → Backend / Frontend → Run workflow** on `deploy`.

The browser talks to the back end directly (cross-origin, `CORS_ORIGINS`), not through a Vercel rewrite: a chat turn is a long Server-Sent Events stream, and a subagent's question can wait up to 180 s for the answer.

## Files

| Path | Purpose |
|---|---|
| `backend/Dockerfile` | Back-end image, built from the repository root (it needs `classes/`, `utils/`, `config.yaml`); `.dockerignore` keeps everything else out |
| `deploy/compose.yaml` | The back end as compose project `travel-planner` on the network of language-tutor, no published port |
| `deploy/Caddyfile` | The API's site for language-tutor's Caddy (`__API_DOMAIN__` is filled in by `deploy.sh`) |
| `deploy/deploy.sh` | Runs on the server: pull the image, start it, wait for healthy and ready, roll back on failure, write the Caddy site and reload Caddy, remove old images |
| `deploy/.env.example` | Template of the server's `~/travel-planner/.env` (secrets live only on the server) |
| `frontend/vercel.json` | Vercel settings: Vite build, SPA fallback, security and cache headers; Vercel's own Git deployments off, so only tested commits are deployed |
| `frontend/config/csp.ts` | Content Security Policy, written into the built pages with the back end's origin |
| `.github/workflows/backend.yml`, `frontend.yml` | CI/CD |

## One-time set-up

### 1. Let language-tutor's Caddy import other sites

Caddy and ports 80/443 belong to language-tutor, so the Travel Planner gets a site file in a folder that its Caddy imports. The change in the language-tutor repository (prepared, three lines and a note):

- `deploy/Caddyfile`: `import /etc/caddy/sites/*.caddy` at the end (an empty folder is fine);
- `deploy/compose.yaml`, service `caddy`: the volume `./sites:/etc/caddy/sites:ro`;
- `deploy/deploy.sh`: `mkdir -p sites` before `docker compose up` (so the folder belongs to `ubuntu`, not to root);
- `.gitignore`: `deploy/sites/`.

Pushing it to language-tutor's `main` redeploys language-tutor and recreates its Caddy with the new volume (a few seconds without HTTPS for language-tutor).

The Travel Planner's container joins language-tutor's default network `language-tutor_default`, where Caddy reaches it as `travel-planner-backend:8000`. Its service name must never be `backend` (language-tutor's back end), or Caddy would split language-tutor's traffic between both.

### 2. API host name

Pick a host name for the API other than language-tutor's, with a DNS A record pointing at the VM. Without your own domain use sslip.io, e.g. `travel-141-147-1-2.sslip.io` for `141.147.1.2`. Caddy gets the Let's Encrypt certificate at the first request.

### 3. Azure access from the VM

The VM is outside Azure, so there is no managed identity. The back end uses a **service principal**: `DefaultAzureCredential` picks it up from `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` in the server's `.env` (`EnvironmentCredential`). The same roles as the planned managed identity (`azure_app_config.md`, section 8):

```bash
az ad sp create-for-rbac --name travel-planner-vm-backend      # prints appId, password, tenant: keep the password safe
SP_OBJECT_ID=$(az ad sp show --id <appId> --query id -o tsv)
RG=aiagent-travel9871v6-rg

az role assignment create --assignee-object-id "$SP_OBJECT_ID" --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" \
  --scope "$(az keyvault show -g $RG -n aiagent-travel9871v6-kv --query id -o tsv)"
az role assignment create --assignee-object-id "$SP_OBJECT_ID" --assignee-principal-type ServicePrincipal \
  --role "Foundry User" \
  --scope "$(az cognitiveservices account show -g $RG -n aiagent-travel9871v6 --query id -o tsv)"
az cosmosdb sql role assignment create -g $RG --account-name aiagent-travel9871v6-cosmos \
  --role-definition-id 00000000-0000-0000-0000-000000000002 --principal-id "$SP_OBJECT_ID" --scope "/"
```

`Foundry User` was called *Azure AI User* before; use the name your subscription shows. The client secret expires (one year by default): renew it with `az ad sp credential reset --id <appId>` and update `.env`.

### 4. Entra External ID

The web app's app registrations `travel-planner-api` and `travel-planner-web` must exist (`backend/README.md`, "Set up the app registrations"). Add `https://<project>.vercel.app/redirect.html` as a redirect URI of `travel-planner-web` (platform *Single-page application*). Until they exist, the API answers `503 AUTH_NOT_CONFIGURED` and the app cannot sign anyone in.

### 5. The server

```bash
ssh ubuntu@<public-ip>
mkdir -p ~/travel-planner && cd ~/travel-planner
# .env.example comes with every deployment; for the first one copy it from the repository (deploy/.env.example)
nano .env          # KEY_VAULT_URL, AZURE_*, CORS_ORIGINS, API_DOMAIN, CADDY_SITES_DIR
chmod 600 .env
```

`CORS_ORIGINS` must contain the Vercel URL from step 6. After changing `.env`, apply it with `docker compose up -d` in `~/travel-planner`.

### 6. Vercel

Create a second project (the Hobby plan allows several) and link it from `frontend/`:

```bash
cd frontend
npx vercel@66.6.0 link        # new project, e.g. travel-planner; writes .vercel/project.json (git-ignored)
```

`vercel.json` sets the framework (Vite), the build and the output folder, so the dashboard needs nothing else; leave *Root Directory* empty (the workflow runs the CLI inside `frontend/`). `orgId` and `projectId` in `.vercel/project.json` are the two IDs for GitHub. Create a token under *Account Settings → Tokens*.

The Hobby plan is free for personal, non-commercial use only.

### 7. GitHub settings

On your computer, create a key used only by CI and authorize it on the server (or reuse language-tutor's CI key):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/travel-planner-ci -N "" -C "github-actions travel-planner"
ssh-copy-id -i ~/.ssh/travel-planner-ci.pub ubuntu@<public-ip>
```

Then the secrets and variables of this repository (Settings → Secrets and variables → Actions, or with `gh` from the repository folder):

```bash
gh secret set SSH_PRIVATE_KEY < ~/.ssh/travel-planner-ci
gh secret set SSH_KNOWN_HOSTS --body "$(ssh-keyscan -t ed25519 <public-ip>)"
gh secret set SSH_HOST --body "<public-ip>"
gh secret set SSH_USER --body "ubuntu"
gh secret set VERCEL_TOKEN --body "<token>"
gh secret set VERCEL_ORG_ID --body "<orgId>"
gh secret set VERCEL_PROJECT_ID --body "<projectId>"
gh variable set API_URL --body "https://<API_DOMAIN>"
gh variable set VM_PLATFORM --body "linux/arm64"        # optional, the default; linux/amd64 for an x86 VM
```

The deploy jobs run in the environment `production` (created by the first run). Under Settings → Environments you can add required reviewers to approve each deployment.

## How a deployment works

**Back end** (`backend.yml`):

1. `test`: `pytest` in `backend/` (offline, fake Azure services).
2. `image`: builds `backend/Dockerfile` on a native arm64 runner (`ubuntu-24.04-arm`, free for public repositories) and pushes `ghcr.io/<owner>/travel-agent-planner/backend:sha-<commit>` with the job's token. Pull requests only build.
3. `deploy`: copies `compose.yaml`, `deploy.sh`, `Caddyfile` and `.env.example` to `~/travel-planner` and runs `deploy.sh <image>` over SSH, with the job's token on stdin. The server pulls with a throw-away Docker config, so no registry credential stays on it, and the GHCR package can stay private.
4. `deploy.sh`: tags the image `travel-planner-backend:current` (the previous one becomes `:previous`), `docker compose up -d`, waits until the container is healthy (`/health/live`) and ready (`/health/ready`: Key Vault, Cosmos DB and Foundry reached with the service principal). If not, it prints the logs, goes back to the previous image and fails the job. Then it writes `travel-planner.caddy` into `CADDY_SITES_DIR` and reloads Caddy; Caddy checks the whole configuration first, and a refused site is put back. Images older than the previous one are removed.
5. The job checks `https://<API_DOMAIN>/health/ready` from outside.

**Front end** (`frontend.yml`): `npm ci`, lint, type check, Vitest and build; then `vercel pull`, `vercel build --prod` with `VITE_API_BASE_URL` = `API_URL` and `vercel deploy --prebuilt --prod`. The build writes the back end's origin into the Content Security Policy (`frontend/config/csp.ts`) and stops on a value that is not an https URL.

The two workflows are independent: when one push changes both parts, either may finish first.

## Everyday use

| Task | How |
|---|---|
| Deploy | Push or merge to `deploy`. Tests run first; a failing test stops the deployment. |
| Redeploy | Actions → Backend / Frontend → Run workflow |
| Roll back the back end | `git revert <commit>` and push; faster: `ssh` in, `cd ~/travel-planner && docker tag travel-planner-backend:previous travel-planner-backend:current && docker compose up -d` |
| Roll back the front end | Vercel dashboard → Deployments → an earlier one → *Promote to Production* (or `vercel rollback`) |
| Logs | `ssh ubuntu@<public-ip>`, then `cd ~/travel-planner && docker compose logs -f` |
| Change settings | Edit `~/travel-planner/.env`, then `docker compose up -d` |

## Notes

- **Open conversations end with every back-end deployment or restart**: they live in the process (one replica, `backend/app/services/conversation_manager.py`). The front end then shows that the conversation has expired, and the user starts a new one. Long-term memory in Cosmos DB is not affected; the ended chats are saved for fine-tuning at shutdown (when Azure is reachable within the 30 s stop time), but get no memory proposal.
- **arm64 runners** are free only for public repositories. If the repository becomes private, set `VM_PLATFORM` and build with QEMU emulation (`docker/setup-qemu-action`) on `ubuntu-latest`, or build on the server.
- **Branch protection:** the workflows are path-filtered, so do not make their checks *required* (a pull request that touches only the front end would wait forever for the back-end check).
- **First sign-in in production:** check the browser's developer tools for a CSP violation for `https://login.microsoftonline.com`; if there is one, add it to `connect-src` in `frontend/config/csp.ts` (decision of 2026-11-04).
