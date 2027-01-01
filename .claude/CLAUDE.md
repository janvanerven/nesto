# Nesto

Self-hosted household management app. Mobile-first SPA in the Canal Town design system (host mascot Beatrice, sage green).

Deployment follows Pontus, Gardo and Kajo: the environment is kept to a minimum. The backend needs exactly one variable, `SECRET_KEY`, because of the owner's rule: **keys that encrypt stored data live in the environment, not beside the data**. Never write it to, read it from, or copy it into the data folder or the database, and don't generate it at first start. Nesto makes its Web Push pair itself at first start (sealed in the database). You sign in through OIDC. Until a provider is set up, the way in is the backup code the backend prints in its log at every start; it leads to the set-up page and stops working once a provider is in effect. Everything else is set in the app: single sign-on, Avizo, Céleste, Sekura, Kluzo, the mail server, digest hours and the calendar servers at home are saved in the database (`server_settings`) and changed under Settings → "Nesto as a whole". An environment variable of the old name still wins over the saved value and makes it read-only there; at start `server_settings.adopt_environment()` copies what the environment holds into the saved settings, so an older setup can drop its `.env` after one start. Keep it that way: don't add another setting that has to be in the environment. Don't bring back a password, and don't add a setting or variable that switches the backup code on or off: it is on exactly while there is no provider.

## Tech Stack

**Backend:** FastAPI, SQLAlchemy 2.0 (async), aiosqlite, Alembic, PyJWT, httpx, Pydantic Settings, caldav, icalendar, cryptography, Pillow, aiosmtplib, pywebpush, tzdata (deps pinned in `uv.lock`; images and CI install from it)
**Frontend:** React 19, TypeScript, TanStack Router (file-based), TanStack Query, Zustand, Tailwind CSS v4, Framer Motion, lucide-react (icons), oidc-client-ts, vite-plugin-pwa (service worker in `src/sw.ts`), Vitest
**Auth:** OIDC via Authentik with JWT/JWKS validation, refresh tokens (offline_access); provider set in the app; a backup code for set-up
**Infra:** Docker Compose, SQLite (WAL mode), nginx reverse proxy, GitHub Actions CI, GHCR images

## Project Structure

```
backend/app/
  main.py          # FastAPI app, CORS, router registration, logging setup, three background loops (digests every minute, reminders every 15 min, CalDAV sync every 5 min)
  backup.py        # `python -m app.backup loop|once|pre-migration` (verified SQLite backups)
  reset_sign_in.py # `python -m app.reset_sign_in`: delete the saved sign-in provider when nobody can sign in
  logging_config.py
  config.py        # What the environment gives: `SECRET_KEY` (required, the sealing key) and what it may give besides
  database.py      # Async SQLAlchemy engine, session, SQLite pragmas
  auth.py          # JWT decode via PyJWKClient (issuer + client id from server_settings), user auto-upsert, `settings_actor` (a person or a set-up session); also tells an access token from a person signed in
  token_auth.py    # Access tokens (Céleste): the two route lists, the never list, the two groups
  kluzo_gate.py    # Kluzo in shadow: what is asked for each route, and the middleware that asks
  vendor/          # kluzo_client, copied unchanged by scripts/sync_kluzo_client.py
  mcp_server.py    # `/mcp`: one tool for each route on the two token lists, asked of the app itself
  errors.py        # `code` beside `detail` on every error
  models/          # SQLAlchemy ORM (user, household, task, event, shopping_list, loyalty_card, calendar_sync, sekura, contact, ai_settings, notice, comment, push_subscription, reminder_sent, notification, chores (task completions), meal, expense)
  schemas/         # Pydantic request/response models with validation
  routers/         # API routes: /api/auth, /api/households, /api/households/{id}/tasks, /api/households/{id}/events, /api/households/{id}/members, /api/households/{id}/lists, /api/households/{id}/cards, /api/households/{id}/documents (Sekura proxy), /api/households/{id}/birthdays, /api/households/{id}/contacts, /api/households/{id}/assistant/settings (the key for reading recipes), /api/households/{id}/notices, /api/households/{id}/comments, /api/auth/me/push-subscription, /api/auth/me/notifications (inbox), /api/settings (`server_settings.py`: Nesto as a whole), /api/sign-in (`sign_in.py`: provider for the app, backup code), /api/households/{id}/meals + /expenses (both in `routers/modules.py`), /api/calendar/*
  services/        # Business logic (user_service, household_service, task_service, event_service, shopping_list_service, loyalty_card_service, digest_service, calendar_connection_service, calendar_sync_service, feed_service, external_event_service, crypto_service, sekura_service, sekura_connection_service, birthday_service, contact_service, list_suggestion_service, safe_fetch, net_guard (allowlists for push endpoints and CalDAV hosts), notice_service, comment_service, push_service (also writes the inbox and sends to Avizo), avizo (the one client of the Avizo notification center), kluzo (connection to Kluzo, telling it the households, the mismatch log), search_service, expense_service (splits, balances, settle-up, CSV), reminder_service, recurrence (the one recurrence engine), timeutil (household-local time), mailer (the one SMTP sender), sent_log (persistent dedup for reminders and digests), server_settings (the saved settings of Nesto as a whole: env wins, adoption, sealing, in-memory copy), setup_session (backup code, lockout, set-up sessions), asked (`dry_run`, `request_id`, `expect` on the changes a token may make), previews (what such a change would do, in the app's words); ai/ = openrouter, recipe_extract, settings_service, rate_limit, models: reading recipes only)
backend/alembic/   # Async migrations
backend/tests/     # pytest-asyncio tests

frontend/src/
  routes/          # TanStack Router file-based routes (__root, index, login, callback, setup (where the backup code leads), tasks, onboarding, settings, calendar, lists, lists.$listId, cards, cards.$cardId, documents, documents.index, documents.folder.$folderId, documents.file.$fileId, birthdays, birthdays.index, contacts, contacts.index, contacts.$addressId, notices, more, search, inbox, meals, expenses). `__root.tsx` holds the HouseholdGate: the only place that decides loading / failed / no household
  api/             # apiFetch client with token refresh + session expiry, React Query hooks per domain (calendar-sync.ts for CalDAV connections + external events, sekura.ts for Sekura document vault, birthdays.ts for birthday CRUD, contacts.ts for addresses + people, assistant.ts for the OpenRouter key + model, notices.ts, comments.ts, push.ts, inbox.ts, search.ts, meals.ts, expenses.ts, links.ts for where Céleste/Avizo are + the push key, server-settings.ts for Nesto as a whole)
  auth/            # config.ts (the provider, asked of `/api/sign-in` before the app is shown and remembered on the device), manager.ts (the one UserManager, made at first use after the provider is known; `renewSession()`), provider, setup-session.ts (the backup code's session)
  components/      # ui/ (Button, Card, Input, Avatar, Fab, PriorityDot, BottomSheet, Toaster, CommentButton, Tabs, Switch, Mascot/MascotSays, EmptyState), notices/, comments/ (comments-sheet with @mentions), layout/ (bottom-nav), tasks/ (task-card, create-task-sheet, edit-task-sheet, rotation-picker), calendar/ (week-strip, month-grid, event-card, external-event-card, birthday-card, create-event-sheet, edit-event-sheet, add-calendar-sheet), lists/ (list-card, create-list-sheet, edit-list-sheet, kind-picker, suggestions-sheet, add-recipe-sheet, recipe-group), cards/ (loyalty-card-card, create-card-sheet, edit-card-sheet, barcode-display), documents/ (folder-contents, breadcrumbs, folder-card, file-card, upload-file-sheet, create-folder-sheet, rename-sheet), birthdays/ (birthday-form, birthday-card, create-birthday-sheet, edit-birthday-sheet), contacts/ (address-card, address-form-sheet, address-picker, person-sheet, person-row, person-draft, delete-address, sheet-parts), assistant/ (celeste-panel + celeste-link = the page of the separate Céleste service), notifications/ (avizo-bell + avizo-widget = Avizo's bell), settings/ (assistant-settings = the key for reading recipes, household-members, server-settings = Nesto as a whole, also the body of /setup)
  offline/         # define.ts (offline-capable changes: registry, queue, optimistic apply), query-client.ts (the QueryClient, saved to IndexedDB), warm-cache.ts (pre-loads everyday data), offline-banner.tsx
  live/            # use-live-updates.ts (server-sent events -> refresh matching queries)
  stores/          # Zustand stores (theme-store, toast-store, celeste-store)
  utils/           # recurrence.ts (recurrence engine, mirrors backend/app/services/recurrence.py), submit.ts (afterSubmit: reset a form only once the save succeeded), dates.ts, money.ts (cents <-> text), contacts.ts (search, envelope text, map link, label suggestion, birthday formatting, person lookup)
  assets/          # fonts/ (Lato, Space Grotesk), mascots/ (portraits + Bas), scenery/ (4 places x 4 seasons)
  styles/          # Tailwind CSS v4 theme = Canal Town tokens for Nesto, light/dark
```

## Running

```bash
docker compose up      # Dev: backend:8000, frontend:5173. .env needs SECRET_KEY. First time: docker compose exec backend python -m alembic upgrade head
docker compose -f docker-compose.prod.yml up  # Prod: nginx:8080 (prebuilt images from GHCR)
docker compose logs backend                   # the backup code, to sign in before single sign-on is set up
```

## Production Architecture

Prod uses prebuilt multi-arch images from `ghcr.io/janvanerven/nesto/{backend,frontend,nginx}:latest`, built by GitHub Actions whenever a pull request is merged into `main`. The version comes from the `VERSION` file at the repo root: when it names a version with no git tag yet, the images are tagged `X.Y.Z`, `X.Y` and `latest` and the workflow creates the git tag `vX.Y.Z`; when it was not bumped, only `latest` (and `sha-<commit>`) is published. **To release: bump `VERSION` in the pull request.** A manually pushed `v*` tag still builds too. No source checkout needed on the deploy server — just `docker-compose.prod.yml`.

- **frontend** — serves the static dist files via its own nginx. No environment, nothing written at start (`/config.js` is gone and answers 404 on purpose, so an app installed before keeps its saved copy until it updates)
- **nginx** — reverse proxy with security headers and rate limiting; proxies `/api/` and `/mcp` to backend, everything else to frontend. No environment. For every page (`location /`, not `/assets/`) it asks the backend `GET /api/page-policy` through `auth_request` and puts the answer into the CSP: `connect-src` gets the sign-in provider's origin, `frame-src` the origins of Céleste and Avizo or `'none'` (`page-policy.conf` checks the answer again). So those settings need no restart; while the backend is down pages answer 500 rather than go out with a wrong policy. CI runs `nginx -t` on the built image: the configuration can't be tried any other way
- **backend** — FastAPI app. No environment needed

The app asks `GET /api/sign-in` for the provider before it renders (`auth/config.ts`), remembers the answer in localStorage (`nesto-sign-in`) so it starts offline, and reloads itself when the server later says something else. The redirect address is always `<origin>/callback`.

## Key Conventions

- **File naming:** kebab-case for frontend files, snake_case for Python
- **Imports:** `@/` alias for `frontend/src/`
- **API routes:** All prefixed with `/api/`
- **Auth:** All protected endpoints use `Depends(get_current_user_id)` which auto-upserts the user
- **IDs:** Text/UUID strings, generated with `uuid.uuid4()`
- **Task updates:** Explicit field allowlist (`_UPDATABLE_FIELDS`), no mass-assignment
- **Invite codes:** Single-use, deleted after consumption, 7-day expiry, 10 characters shown as `ABCDE-FGHJK` (join normalises case, dashes and pasted links), at most 10 open per household. Invite link is `/onboarding?invite=CODE`; the code is parked in sessionStorage across sign-in.
- **Roles:** `household_members.role` is `owner` (exactly one) or `member`. Owner-only: remove a member, transfer ownership. Anyone can leave (an owner leaving hands over to the longest-standing member; the last member cannot leave). Removing/leaving goes through `household_service._detach_member`, which also drops that person's CalDAV connections, invites and feed token and unassigns their reminders. Use `household_service.is_owner`, never `households.created_by`, for permission checks.
- **Token refresh:** API client deduplicates concurrent refresh calls; redirects to OIDC login on session expiry
- **Queries:** React Query hooks gate on `hasToken()` to avoid pre-auth 401s
- **UI terminology:** "Reminders" in UI (backed by `tasks` table in DB)
- **Dark mode:** System preference by default, manual toggle in settings, stored in localStorage (`nesto-theme`)
- **Onboarding:** First name step → household create/join. First name stored on user model.
- **AI:** Nesto has no assistant of its own (removed in 1.15.0): conversations are Céleste's. The only thing Nesto asks a language model is to read the ingredients out of a recipe page. Its OpenRouter key + model live in per-household settings (`household_ai_settings`, key encrypted), not env vars, under Settings → Recipes; the API path is still `/assistant/settings`. In-memory cap of 200 AI calls/household/day.
- **Sign-in and set-up:** The provider (issuer, client id) and Nesto's own address are one saved setting (`sign_in`), changed on Settings after the provider answered discovery (`_discovered_issuer`: https outside development, saved as the provider names itself, because tokens are checked against that exact issuer). If the environment names `OIDC_ISSUER_URL` or `OIDC_CLIENT_ID` it wins for all of it. The backup code (`services/setup_session.py`) only works while no provider is in effect (`enabled()`: none saved, none in the environment; owner's decision). Then it is made at every start, printed in the log, kept in memory only, good for 24 hours, compared in constant time, behind a lockout of 5 wrong tries per address in 15 minutes (`client_address` believes nginx's `X-Real-IP` only from a private peer). With a provider in effect nothing is printed, `POST /api/sign-in/code` answers 403 and set-up sessions stop being accepted, so saving single sign-on ends set-up (the card is last on `/setup`). Removing the provider in Settings prints a new code at once. Locked out by a wrong provider: `python -m app.reset_sign_in` in the backend container deletes the saved one, and after a restart the code is printed again. The code gives a **set-up session**: an HS256 token signed with a key that lives in memory, accepted by `auth.settings_actor` and by nothing else. Household and personal routes take `get_current_user_id`/`decode_token` (RS256 with a key id, from the provider), so a set-up session reaches none of them; `tests/test_sign_in.py` tries every route. Never give a route with personal data `settings_actor`. Changing the provider changes everyone's user id (`sub`): the UI says so.
- **Who may change Nesto as a whole:** Nesto has no administrators. `household_service.is_server_admin`: the owner of the first household made (oldest `created_at`); before there is a provider, a set-up session. An install upgraded from an `.env` never sees a code: its provider is adopted, and the first household's owner changes everything in Settings (sign-in too, once `OIDC_*` are out of the environment). `/api/auth/me/integrations` tells the app (`admin`).
- **Server settings:** `services/server_settings.py` is the only place these are read: accessors such as `avizo()`, `smtp()`, `sign_in()`, `celeste_url()` give the environment's value when there is one (`from_env`), else the saved one, from memory (`load()` at start, `save()` keeps it in step; one backend process). Never read `settings.smtp_host` and the like elsewhere, and never compute something from them once at import or start: a change must work without a restart. Secrets (`SECRETS`) are sealed with `crypto_service` and never returned by the API (`key_set`, `password_set`). A new setting needs: an accessor, a line in `adopt_environment()` if it has an old variable, a route in `routers/server_settings.py`, a card in `server-settings.tsx`.
- **The sealing key:** `settings.secret_key`, from `SECRET_KEY` in the environment only: required (at least 32 chars, or the backend does not start), and never kept beside the data (owner's rule, see the top). Both Compose files pass it from `.env` with `${SECRET_KEY:?...}`. The data and the key are backed up separately; `adopt_environment()` does not touch it.
- **Céleste in a frame:** With Céleste's address set (Settings), Home and More show a row (`CelesteRow`) that opens the page `<her address>/embed/nesto` in a sheet; without it there is no assistant. The sheet (`CelesteSheet`) is rendered once in `__root.tsx` and opened through `celeste-store`, so the frame and its conversation survive going to another page. The messages between the two pages (`celeste-link.ts`) are a fixed contract with the Céleste service: check window and origin on what comes in, name the origin on what goes out, and send her nothing but the colour mode. Céleste must have `NESTO_URL` set to the address people use for Nesto in the browser. Both must be https on the same site (same registrable domain) or she can't sign anyone in inside the frame. She answers only on the home network: away from home the sheet says she can't be reached. The rule for a valid address is `server_settings.clean_origin` (an http(s) origin, nothing else: it ends up in a CSP header); `frameOriginOf` in `api/links.ts` and the maps in `nginx/page-policy.conf` check the same again. The app learns the address from `GET /api/auth/me/links` (`useCelesteOrigin`, kept on the device). A page keeps the CSP it was loaded with, so a changed address shows after a reload; the service worker saves `index.html` with its CSP and `sw.ts` renews those headers after each page load, and at once when Settings asks (`reloadForNewAddresses`), so one reload is enough on an installed app too.
- **Access tokens:** Another service (Céleste) asks for a person with a token from a **second** Authentik provider, saved under Settings > Access tokens (`server_settings.tokens()`: issuer, client id, read groups, write groups; no environment variable). Never the sign-in provider: the app in the browser sends that provider's token on every request, so such a token is a person and nothing can hold it to a list (`Tokens.ready` and the settings route refuse it; a sign-in token with `act` or a foreign `azp` gets 403). `auth.decode_token` picks the provider by the token's unverified `iss`/`aud`, checks it, and for an access token asks `token_auth.check_route`: the matched route must be on `TOKEN_READ_ROUTES`, or on `TOKEN_WRITE_ROUTES` with a write group. **Every new route goes on exactly one list in `token_auth.py`** (`tests/test_token_auth.py` fails otherwise), and a delete, anything under `/documents`, sharing, members, sign-in, keys, settings or exports goes on `TOKEN_NEVER_ROUTES`. A token upserts no user. `/mcp` (`mcp_server.TOOLS`) has exactly one tool for each route on the two lists and calls that route in-process with the caller's token, so it opens nothing of its own; a new list route needs a tool. The contract is in `docs/celeste-contract.md`.
- **Changes with a yes:** Every route on `TOKEN_WRITE_ROUTES` takes `dry_run`, `request_id` and `expect` (`Depends(asked.take)`, then `asked.carry_out(see=previews.<x>, run=<the service>)`). Without them the route answers as it always did. `see` changes nothing; the `handled_requests` row is added to the session before the service commits, so the change and its `request_id` are one transaction. A new changing route for tokens needs a preview and its tool must name the three.
- **Errors:** `errors.install` adds `code` beside `detail`; never drop `detail`, the app reads it.
- **Avizo:** Optional, connected on Settings (address + key; `check()` tells Avizo who Nesto is before anything is saved, and there is a test). `services/avizo.py` is the only code that talks to it: `describe()` at start (name, `server_settings.public_url()` as base_url, icon) and `notify_soon()`, called from `push_service.send_push_to_user` and nowhere else, so whatever lands in the inbox also goes to Avizo, with a `priority` (reminders `high`, mentions `normal`, notes `low`). It is sent without waiting and never raises: Avizo being away must not hold up a request or lose a notification. People are addressed by user id (the OIDC `sub`). The key never reaches the browser. With Avizo connected the bell on Home is `AvizoBell` (`useAvizoOrigin`): Avizo's `/widget` page in a frame (`avizo-widget.ts` is Avizo's `embed/notifications.js` written out for Nesto; keep its messages in step with Avizo). Check origin and window on what comes in; Avizo hears only the colours and Nesto's origin. Offline the bell is Nesto's own inbox. With systems named under Settings (`server_settings.avizo_systems()`), every notification also goes to them with `system_message: {kind, about}`; a kind is one of `avizo.KINDS` and never changes its spelling, and no system's name is in the code. A new notification passes `kind=` and `about=avizo.about(...)` through `send_push_to_user`.
- **Kluzo:** Optional, the household's authorisation service, connected on Settings (`services/kluzo.py`). **It decides nothing**: Nesto's own rules answer every request. Modes are `off` (not a word to Kluzo) and `shadow`. Connecting is by request with a fingerprint only; Nesto asks Kluzo to take over the sign-in client and never changes its sign-in from the answer. Approving leaves sign-in as it was; only Kluzo's own "Let Kluzo decide who may open Nesto" changes it. Credentials and the request's secret are sealed in `server_settings` and tied to one address; no environment variable. The sign-in client is public, so the secret is Kluzo's own (`secret_for: kluzo`, keep every key the library gives): server to Kluzo only, never for sign-in, never returned or logged. The differences shown to the first household's owner are by person only for their own household and Nesto as a whole; other households are numbers per permission and route, with no id (`kluzo.view(viewer)`). In shadow, `app/kluzo_gate.py` asks after Nesto has let a request through: **every new route goes on `CHECKS` or `NOT_ASKED` there** (`tests/test_kluzo.py` fails otherwise). A service that allows something only because the person owns the household calls `kluzo_gate.owner_power()`. A change of households or members calls `kluzo.changed()` after the commit. Only ids and fixed words leave Nesto. The client in `app/vendor/kluzo_client/` is a copy made by `scripts/sync_kluzo_client.py`: never edit it. It blocks, so call it through `asyncio.to_thread`, never on the event loop (`guard` in shadow only queues). The routes are for a person, not a set-up session, and never for a token. The mapping: `docs/plans/2026-12-26-kluzo.md`.
- **Recurrence:** One engine, two implementations kept in step by `backend/tests/recurrence_vectors.json` (read by pytest and vitest). Occurrence n is computed from the series anchor, never from the previous occurrence. "Monthly" = same day of month, clamped to month end (31 Jan → 28 Feb → 31 Mar). 29 Feb yearly/birthdays fall on 28 Feb in non-leap years. The `.ics` feed's RRULE is generated by `rrule_for` to match exactly. Tasks keep `recurrence_anchor`. Never add another recurrence implementation.
- **Time:** Event start/end and task due dates are naive wall-clock values in the household's time zone (`households.timezone`, IANA; "UTC" means never set and the app adopts the device zone once; a deliberate UTC is stored as "Etc/UTC"). Anything "now/today"-based on the server goes through `timeutil.local_now/local_today`. Audit timestamps (created_at, ...) are naive UTC in the DB and serialised with a `Z` via `schemas.common.UtcDatetime`; timed external events too.
- **Households:** One household per user: creating or joining a second returns 409.
- **Outbound requests on user input:** Push endpoints must match `net_guard.is_push_endpoint_allowed`; CalDAV URLs go through `net_guard.check_caldav_url` (public addresses only, plus the calendar servers at home named in Settings); recipe pages through `safe_fetch`. Never fetch a user-supplied URL any other way.
- **Reminders UX:** Complete through `useCompleteTask` (toast with Undo). Undo/reopen is `POST …/tasks/{id}/reopen`; recurring reminders keep `previous_due_date` for it.
- **Optional services:** `GET /api/auth/me/integrations` says whether email, push and documents are set up (and `admin`); the UI must not offer what the server cannot do. `GET /api/auth/me/links` gives where Céleste and Avizo are and the public push key.
- **Reminders and digests:** Task reminders from 07:00 local on the due date; event reminders ~1 hour before each occurrence (recurring included, all-day excluded); digests at the hours set in Settings, local time. All dedup through `reminders_sent` (stamp before send), so nothing lives in memory. Empty daily digests are not sent.
- **PATCH semantics:** Omitted field = unchanged; explicit `null` clears a nullable field and is ignored for NOT NULL columns (`_NOT_NULLABLE` sets in services). Frontend edit sheets must send `null`, not `undefined`, to clear.
- **Frontend errors:** Failed mutations show a toast globally (`MutationCache.onError` in `main.tsx`). A mutation whose caller renders its own inline error sets `meta: { silentError: true }`. Create sheets reset via `afterSubmit(onSubmit(x), reset)`.
- **Route guards:** Pages may assume the households query is loaded (HouseholdGate). Never treat `households === undefined` as "no household".
- **Offline:** The query cache is saved on the device (IndexedDB, one week, cleared on sign-out or when another person signs in; `sekura`, `ai-settings`, `feed-token` are never stored). Reminders, lists and their items, events and Board notes can be changed offline: each such change is a `defineOffline(...)` entry in its `src/api/*.ts` file and its hook is `useOfflineMutation`. A definition has `request`, `apply` (show it now), `touches` (what to refresh) and, for creates, `provisional`. They run one at a time in order and survive a restart. Everything else needs a connection and fails at once with a toast (`networkMode: 'always'`). Do not put offline logic in components.
- **Client ids:** Creates for tasks, events, lists, list items, notices, meals and expenses accept an `id` (UUID) from the app; a repeat of the same create returns the first one. This is what makes replaying offline changes safe, so keep it when adding an offline-capable create.
- **Live updates:** `services/live.py` publishes a topic after every successful write under `/api/households/{id}/…` (ASGI middleware, no data in the message); the app listens on `GET …/stream` and invalidates the matching query keys (`TOPIC_KEYS`). A new router segment needs an entry in `live._TOPICS` and in `TOPIC_KEYS`. In-process only: relies on the single backend worker.
- **Straight to single sign-on:** The sign-in page goes to the provider by itself, once (`auth/straight.ts`, the same rule in every app: `sign-in.md` in the principles repository), when the server confirms the provider (`signInConfirmed`). Not after signing out of Nesto, after a sign-in that failed (`/login?error=`), or at `?signin=manual`. The page that was asked for is kept in sessionStorage. Signing out is local (`removeUser`), never `signoutRedirect`: that ends the sign-in for every app.
- **Signed in:** Pages check `auth.user`, not `auth.isAuthenticated`: offline an expired token cannot be renewed and the saved data must still show. A refresh that fails for lack of a connection never redirects to login (`isNetworkFailure`).
- **Design system:** Canal Town (`janvanerven/design`), Nesto theme. Tokens live in `styles/index.css` and nowhere else: `primary`/`on-primary` (actions; never `text-white`), `accent` (copper, decorative only), `error` (errors and destructive actions), `edge` (control borders), `line` (card borders, dividers), `tint` (hover/selected/icon marks), `background` (canvas), `surface`. Flat: 1px borders, no shadows except floating layers, no gradients. Radii: controls 8px, cards 10px, sheets 12px. Headings are Space Grotesk (set on `h1`–`h3`), body Lato; both bundled from `assets/fonts` with their licences in `public/licenses/`; the app loads nothing from other origins. Icons are Lucide at stroke 1.75. One primary button per task; switch views with `Tabs`, on/off with `Switch`.
- **Mascots:** Beatrice hosts (login, Home), Céleste fronts the AI assistant, Ilse the numbers (expense balance, chore stats), Bas the first steps (onboarding). Use `Mascot`/`MascotSays`; art only where it serves the screen, never inside a busy form. Every empty screen or overview uses `EmptyState`: a pale seasonal `place` (terrace, market, park, library) with a `cast` of one or more residents (`bas`, `ilse`, `bas-ilse`, `bruno` = Sekura's archivist, for documents, or `beatrice-bruno`, for a cleared inbox only; figures are cut from the pose sheets in `janvanerven/design`). Errors, offline and "no search results" use `plain` (text only). Colours people pick (cards, calendars) and avatar colours come from `utils/palette.ts`. No emoji in the UI: use a Lucide icon. Scenery is not precached by the service worker.
- **Passed away:** `people.deceased_on` (date, nullable; set on a birthday or a contact person, `null` clears). The age then stops at that date; the calendar, Home, Birthdays ("In memory"), digests and the `.ics` feed show a quiet remembrance instead of a celebration, plus a yearly day of remembrance on the anniversary of the passing (`isPassingAnniversaryOn`). Never show "turns N" or a cake for someone with `deceased_on`.
- **Navigation:** Bottom nav has Home, Reminders, Calendar, Lists, Board and a "More" tab that groups Meals, Expenses, Cards, Documents, Contacts, Birthdays, and Settings into a secondary hub page. Search and the Inbox bell are in the Home header.
- **Calendar:** Week, month and agenda views (choice kept in localStorage `nesto-calendar-view`); `/calendar?date=YYYY-MM-DD` opens on a day. One occurrence of a repeating event is removed with `POST …/events/{id}/exclude` (stored in `events.excluded_dates`, honoured by the recurrence engine, reminders, digests and the feed's EXDATE); "change only this one" = exclude + create a standalone event.
- **Inbox:** `push_service.send_push_to_user` is the one place a notification is sent, and it always records it in `notifications` first (kept: latest 100 per person), so the inbox works without push. Never send a push any other way.
- **Undo for deletes:** Deletes of reminders, list items, notes, events and single occurrences go through `useOfflineMutation(...).undoable(input, message)`: applied on screen at once, sent after 5 s unless Undo is tapped.
- **Chores:** A repeating reminder with `rotation` (JSON list of ≥2 member ids) passes `assigned_to` to the next person on each completion (people who left are skipped); reopen gives the turn back. Every real completion is a `task_completions` row (`GET …/tasks/stats`). `predictCompletion` in `api/tasks.ts` mirrors the hand-over for offline use.
- **Money:** Whole cents (integers) everywhere, never floats; `utils/money.ts` is the only place it becomes text. An expense's shares always add up to its amount (`expense_service.split_equally` hands out leftover cents). A payback is an expense of kind `settlement` with one share. Balances cover everything ever recorded and always sum to zero. Currency is per household (`households.currency`), display only. Meals and expenses need a connection (not offline-capable).

## Testing

```bash
cd backend && pytest tests/        # asyncio_mode = "auto"
cd frontend && npm test            # vitest (recurrence vectors shared with the backend)
cd frontend && npx tsc --noEmit
```

CI (`.github/workflows/ci.yml`) runs on every pull request, and again as the first step of the image build on main: lockfile check, pytest, single Alembic head, migrations on an empty DB, the Kajo manifest (`backend/scripts/check_manifest.py`, `kajo_label.py`: every `${VAR}` of `docker-compose.prod.yml` is named in `kajo.yaml`, and all three images carry the `io.kajo.app` label), typecheck, vitest, build. Builds are queued one at a time so `latest` ends on the newest commit.

## Security Notes

- `SECRET_KEY` must be set, at least 32 chars; it is only ever in the environment, never in the data folder, the database or a backup
- The backup code is never written to disk and is off while a provider is in effect; a set-up session reaches only `/api/settings`
- Saved secrets (Avizo key, mail password, push private key) are sealed and never returned
- An access token is off until Settings names its provider and a read group, reaches only the two lists in `token_auth.py`, and never deletes, shares or touches documents, members, keys or settings
- CORS restricted to specific methods/headers
- Containers run as non-root (appuser/node, nginxinc/nginx-unprivileged)
- OpenAPI docs disabled in production
- nginx has security headers (CSP, X-Frame-Options, etc.), rate limiting (20r/s + burst 40), and request size limits
- Assigned_to validated against household membership before accepting
- JWTs must carry exp, iat and sub; unknown key ids trigger at most one JWKS refresh a minute
- Document thumbnails are served only after Sekura confirms access with the caller's key
- .env is gitignored; .env.example has no real secrets

## Database

SQLite with WAL mode, async via aiosqlite. Tables: users, households, household_members (+ feed_token), household_invites, tasks, events, shopping_lists, shopping_items, loyalty_cards, calendar_connections, external_events, sekura_connections, contact_addresses, people, household_ai_settings, shopping_list_recipes, household_notices, comments, push_subscriptions, reminders_sent (dedup log for reminders and digests), notifications, task_completions, meals, expenses, expense_shares, server_settings (key/value; Nesto as a whole), kluzo_mismatches (what Kluzo would not have allowed), handled_requests (answers kept for a `request_id`, 48 hours). `events.location`, `events.excluded_dates`, `tasks.rotation`, `households.currency`, `households.timezone`, `household_members.role`, `tasks.recurrence_anchor`, `tasks.previous_due_date`, `people.deceased_on`. `shopping_lists.kind` (groceries/wishlist/packing/other), `shopping_items.recipe_id`. Birthdays are people with a birthday (no `birthdays` table; `/birthdays` API reads/writes `people`). Alembic for migrations. Indexes on all FK/filter columns.

User model includes: id, email, display_name, first_name (nullable), avatar_url, created_at, last_login, email_digest_daily, email_digest_weekly.

The `backup` service (backend image, `python -m app.backup loop`) writes a verified copy to `./backups/` daily, 7-day retention, pruning only after a successful backup. The backend snapshots the DB to `data/pre-migration/` before any schema change. Never back up by copying the file (WAL).

## API Endpoints

- `GET /api/health` — Liveness + database round trip (503 when the DB is unavailable)
- `GET/PATCH /api/auth/me` — Current user info / update first_name
- `GET /api/page-policy` — For nginx: `X-Connect-Src` and `X-Frame-Src` headers for the pages' CSP (204, open)
- `GET /api/sign-in` — `{oidc: {authority, client_id} | null, code}` (open; `code`: the backup code is in use)
- `POST /api/sign-in/code` — `{code}` → `{token, expires_in}`: a set-up session (401 wrong, 429 locked out, 403 once a provider is in effect)
- `GET /api/settings` — Nesto as a whole (first household's owner; a set-up session while there is no provider): `sign_in`, `avizo`, `tokens`, `celeste`, `sekura`, `email`, `digests`, `calendar`, each with `from_env` (but `tokens`, which has no variable)
- `PUT/DELETE /api/settings/tokens`, `PUT /api/settings/avizo/systems` — Access tokens; the systems that also hear notifications
- `POST /mcp` (and `/mcp/`) — MCP for access tokens only; nginx proxies it like `/api/`
- `PUT/DELETE /api/settings/sign-in`, `PUT/DELETE /api/settings/avizo`, `POST /api/settings/avizo/test`, `PUT /api/settings/celeste|sekura|email|digests|calendar` — Change one; 409 when the environment sets it
- `GET /api/settings/kluzo`, `PUT/DELETE /api/settings/kluzo/connection`, `PUT /api/settings/kluzo/mode`, `POST /api/settings/kluzo/tell`, `DELETE /api/settings/kluzo/mismatches` — Kluzo (first household's owner, a person only)
- `GET /api/auth/me/integrations` — `{email, push, documents, admin}`: which optional services the server has set up
- `GET /api/auth/me/links` — `{celeste_url, avizo_url, vapid_public_key}`
- `GET/POST /api/households` — List/create households (create takes optional `timezone`; 409 if already in one)
- `PATCH /api/households/{id}` — Update `name`, `timezone` (validated IANA name) and/or `currency` (ISO code)
- `GET /api/households/{id}/search?q=` — Search reminders, events, lists, items, people, addresses, cards and notes
- `GET /api/auth/me/notifications`, `POST …/notifications/read` — Inbox (`{unread, items}`) / mark read
- `POST /api/households/join` — Join via invite code (409 if already in a household)
- `POST /api/households/{id}/invite` — Generate invite code
- `GET /api/households/{id}/invites`, `DELETE …/invites/{code}` — Open invites / revoke (owner or the invite's creator)
- `GET /api/households/{id}/members` — List household members (with `role`, `joined_at`)
- `GET /api/households/{id}/stream` — Server-sent events naming what changed (`{topics: [...]}`); ends after 15 minutes so the app reconnects
- `DELETE /api/households/{id}/members/{userId}` — Remove a member (owner only)
- `POST /api/households/{id}/leave` — Leave the household
- `POST /api/households/{id}/owner` — Transfer ownership `{user_id}` (owner only)
- `GET/POST /api/households/{id}/tasks` — List/create tasks (reminders)
- `PATCH/DELETE /api/households/{id}/tasks/{taskId}` — Update/delete task
- `POST /api/households/{id}/tasks/{taskId}/reopen` — Undo a completion (409 when there is nothing to undo)
- `GET /api/households/{id}/tasks/stats?days=` — Who ticked off how much, and recent completions
- `GET/POST /api/households/{id}/events` — List/create events (with date range filter)
- `PATCH/DELETE /api/households/{id}/events/{eventId}` — Update/delete event
- `POST /api/households/{id}/events/{eventId}/exclude` — Remove one occurrence `{date}` of a repeating event
- `GET/POST /api/households/{id}/meals?start=&end=`, `PATCH/DELETE …/meals/{mealId}` — Meal plan
- `GET /api/households/{id}/expenses` — `{currency, balances, settle, expenses}`
- `POST /api/households/{id}/expenses`, `PUT/DELETE …/expenses/{expenseId}` — Record / replace / delete an expense or payback
- `GET /api/households/{id}/expenses/export.csv` — All expenses as CSV
- `GET/POST /api/households/{id}/lists` — List/create shopping lists
- `PATCH/DELETE /api/households/{id}/lists/{listId}` — Update/delete list
- `POST /api/households/{id}/lists/{listId}/complete` — Archive list + check all items
- `GET/POST /api/households/{id}/lists/{listId}/items` — List/add items
- `PATCH/DELETE /api/households/{id}/lists/{listId}/items/{itemId}` — Update/delete item
- `POST /api/households/{id}/lists/{listId}/items/bulk` — Add many items (optional recipe ref)
- `GET /api/households/{id}/lists/{listId}/suggestions` — Grocery suggestions from archived history
- `GET /api/households/{id}/lists/{listId}/recipes`, `DELETE …/recipes/{recipeId}?remove_items=` — List / remove recipe links
- `POST /api/households/{id}/lists/{listId}/recipes/extract` — Fetch recipe URL + LLM ingredient extraction
- `GET/PUT/DELETE /api/households/{id}/assistant/settings` — OpenRouter key/model for reading recipes (key never returned)
- `POST /api/households/{id}/assistant/settings/test` — Test the saved key
- `GET/POST /api/households/{id}/cards` — List/create loyalty cards
- `PATCH/DELETE /api/households/{id}/cards/{cardId}` — Update/delete loyalty card
- `GET/POST /api/households/{id}/documents/folders` — Root folder listing / create folder (Sekura proxy)
- `GET /api/households/{id}/documents/folders/tree` — Full folder tree
- `GET /api/households/{id}/documents/folders/{folderId}/contents` — Folder contents
- `PUT/DELETE /api/households/{id}/documents/folders/{folderId}` — Rename-move / delete folder
- `POST /api/households/{id}/documents/files` — Upload file (multipart)
- `GET /api/households/{id}/documents/files/{fileId}` — File metadata
- `GET /api/households/{id}/documents/files/{fileId}/download` — Stream file download
- `GET /api/households/{id}/documents/files/{fileId}/thumbnail` — Cached image thumbnail
- `PUT/DELETE /api/households/{id}/documents/files/{fileId}` — Rename-move / delete file
- `GET/POST /api/households/{id}/documents/files/{fileId}/versions` — List / upload versions
- `GET/POST/DELETE /api/households/{id}/documents/trash` — List / restore / empty trash
- `GET/POST/PUT/DELETE /api/households/{id}/documents/shares` — Sharing CRUD
- `GET/POST/DELETE /api/auth/me/sekura` — Sekura connection management
- `POST /api/auth/me/sekura/test` — Test Sekura connection
- `GET/POST /api/households/{id}/birthdays` — List/create birthdays (with computed age; optional `deceased_on`)
- `PATCH/DELETE /api/households/{id}/birthdays/{birthdayId}` — Update/delete birthday (delete only clears it when the person has an address/phone/email/notes)
- `GET /api/households/{id}/contacts` — Addresses with their people + people without an address
- `POST /api/households/{id}/contacts/addresses` — Create address (+ new `people`, `move_people` ids; one transaction)
- `PATCH/DELETE /api/households/{id}/contacts/addresses/{addressId}` — Update/delete address (people kept unless `?delete_people=true`)
- `POST /api/households/{id}/contacts/people` — Create person
- `PATCH/DELETE /api/households/{id}/contacts/people/{personId}` — Update/delete person
- `GET/POST /api/calendar/connections` — List/create CalDAV connections
- `PATCH/DELETE /api/calendar/connections/{id}` — Update/delete connection
- `POST /api/calendar/connections/{id}/sync` — Trigger immediate sync
- `GET /api/households/{id}/external-events?start=&end=` — List external events (RRULE expanded server-side)
- `GET /api/calendar/feed-token` — Get or create .ics feed token + URL
- `POST /api/calendar/feed-token/regenerate` — Replace feed token
- `GET /api/calendar/feed/{token}.ics` — Token-authenticated .ics subscription feed (no OIDC)

## Environment Variables

One is needed: `SECRET_KEY` (backend; seals stored credentials; at least 32 chars; both Compose files take it from `.env` beside them). `.env.example` lists what else may be set.

Compose (`docker-compose.prod.yml`, from the `.env` beside it): `NESTO_VERSION` (image tag), `NESTO_BIND` (bind address of port 8080)
Backend, about the container: `DATABASE_URL`, `ENVIRONMENT` (defaults to production; `development` enables /docs, SQL logging and a sign-in provider on plain http), `LOG_LEVEL`, `CORS_ORIGINS` (only for an app on another origin; unused behind nginx or Vite). Backup service: `BACKUP_DIR`, `BACKUP_RETENTION_DAYS`
Backend, from older setups (each wins over the saved setting, shows read-only in Settings, and is taken over at start): `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_REDIRECT_URI` and `NESTO_URL` (only as Nesto's own address), `AVIZO_URL` + `AVIZO_KEY`, `CELESTE_URL`, `SEKURA_URL`, `SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASSWORD`/`SMTP_FROM`/`SMTP_USE_TLS`, `DIGEST_DAILY_HOUR`, `DIGEST_WEEKLY_HOUR`, `VAPID_PRIVATE_KEY` + `VAPID_PUBLIC_KEY`, `CALDAV_ALLOWED_HOSTS`
Frontend and nginx containers: none. No `VITE_*` variable names a service any more
Dev only: `API_PROXY_TARGET` (run Vite outside Docker)
