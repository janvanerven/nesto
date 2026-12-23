# Nesto audit and feature proposal

**Date:** 2026-12-22 · **Commit audited:** `84a28ca` (main)

## How this was done

Five parallel reviews: backend security, backend correctness and tests, frontend code,
infra/CI/ops, and a hands-on walkthrough of a running instance (two users in one
household, mock OIDC issuer, Playwright at phone size).

What was and was not exercised:

- **Run:** backend test suite (293 passed, 1 failed on Python 3.13 only), coverage,
  `alembic upgrade head` / `downgrade base` / `alembic check`, frontend `tsc` and
  production build, `npm audit`, and every UI feature that does not need an external
  service.
- **Reproduced with scripts:** recurrence bugs, RRULE failures, null-PATCH 500s, the
  backup failure on a read-only mount, the CalDAV blocklist bypass, RRULE timing.
- **Not tested live:** real CalDAV sync, Sekura vault, OpenRouter assistant, SMTP
  email, and web push. Findings in those areas are from reading the code and are
  marked *(code)*; ones that are a reasoned guess are marked *(suspected)*.

## Verdict

The foundations are sound. Tenant isolation held on every route checked (no IDOR
found), secrets are encrypted and never returned, the recipe fetcher's SSRF defence is
strong, the assistant never writes without a tap on Save, and the contacts module is
well built and well tested. No critical security issue was found.

The weak spots cluster in four places:

1. **Time.** Recurrence, timezones and reminders are wrong in several independent
   ways, and the app, the email digest, the `.ics` feed and reminders each implement
   "monthly" differently.
2. **Silent failure in the UI.** Most forms swallow errors, reload bounces to Home,
   and some edits report success while changing nothing.
3. **Operability for anyone but the author.** The published nginx image only allows
   one specific OIDC domain, backups can fail silently, and nothing runs in CI on PRs.
4. **Household lifecycle.** A member cannot be removed and an invite cannot be
   revoked.

---

## Part 1: Findings

Severity is my consolidated ranking, not the individual reviewer's.

### P0: fix first

| # | Finding | Where | Evidence |
|---|---|---|---|
| 1 | **Reload or deep link on 13 routes bounces to Home.** The guard treats "households still loading" as "no household", redirects to onboarding, which redirects to `/`. Push-notification links (`/tasks`, `/calendar`) land on Home for the same reason. | `frontend/src/routes/tasks.tsx:26`, `calendar.tsx:33` and 10 siblings; `onboarding.tsx:21` | Observed |
| 2 | **A failed households request sends existing users to onboarding**, where they can create a second household. The UI then picks `households[0]` from a query with no `ORDER BY`. | `routes/index.tsx:41`, `household_service.py:23-29` | Code |
| 3 | **Published nginx image hardcodes one OIDC domain in the CSP** (`connect-src … https://*.applicatiehub.com`). Any other deployment cannot log in without rebuilding the image. | `nginx/nginx.conf:16` | Confirmed in file |
| 4 | **Nightly backup can fail silently while retention keeps deleting.** The data volume is mounted read-only; a WAL database on a read-only mount only opens while another process has it open. After a reboot the backup runs before the backend touches the DB, fails, sleeps 24 h, and `find -delete` still runs. | `docker-compose.prod.yml:50-63` | Reproduced |
| 5 | **"Monthly" means four different things.** Calendar UI: nth weekday (an event on Thu 31 Dec next recurs 29 Jul). `.ics` feed: same day of month, so subscribed calendars disagree with Nesto. Email digest: nth weekday with a broken overflow branch. Reminders: day of month, drifting permanently after a short month (31 Jan → 28 Feb → 28 Mar). | `frontend/src/utils/recurrence.ts:73-98`, `feed_service.py:39`, `digest_service.py:45-52`, `task_service.py:37` | Reproduced |
| 6 | **Event reminders fire at the wrong time, and never for recurring events after the first.** Events are stored as local wall-clock time and compared to UTC now; `households.timezone` exists but is never read or written. Only the base `start_time` is matched. Task reminders go out at 00:00 UTC rather than in the morning. | `reminder_service.py:69-80,125-137`, `main.py:106` | Reproduced / code |
| 7 | **No way to remove a member, leave, or revoke an invite.** Any member can mint unlimited 7-day invites; a departed housemate keeps contacts, documents, the AI key and a working `.ics` feed until someone edits the database. | `household_service.py`, `routers/households.py` | Code |
| 8 | **No CI on pull requests or pushes.** Tests and `tsc` only run when a `v*` tag is pushed. PRs #2 and #3 merged with no checks. No linter on either side, no frontend tests. | `.github/workflows/build-and-push.yml:3-6` | Confirmed in file |

### P1: high

**Frontend behaviour**

- **Create/edit failures are silent and wipe the form.** Create sheets reset state
  before the request resolves; parents `await mutateAsync()` with no catch. Over-long
  titles, a dropped connection or a 500 leave an emptied sheet and no message. Affects
  tasks, events, lists, cards, birthdays, notices, comments and settings. Contacts
  already does this correctly with `FormError`. (`create-task-sheet.tsx:89-96`,
  `create-event-sheet.tsx:196`, `lists.$listId.tsx:126`) *Observed.*
- **Reminder and event fields cannot be cleared.** Edit sheets map `null` to
  `undefined`, which JSON drops, so unassigning, removing a due date, turning off
  recurrence or clearing a description reports success and changes nothing.
  (`edit-task-sheet.tsx:74-79`, `edit-event-sheet.tsx:107`) *Code.*
- **Installed PWA keeps running the old frontend after a deploy.** The service worker
  never calls `skipWaiting()`/`clientsClaim()`, and `frontend/nginx.conf:17-20` marks
  every `.js` including `sw.js` as immutable for a year. (`src/sw.ts`) *Code.*
- **Daily recurring events vanish after about 2.7 years**: expansion walks from the
  start date with a 1000-iteration cap, in both the frontend and the digest.
  (`recurrence.ts:34`, `digest_service.py:90`) *Reproduced.*
- **Double-tapping "done" on a recurring reminder skips an occurrence**, and a
  completed reminder cannot be reopened. (`task-card.tsx:25`, `task_service.py:104`)
  *Observed.*
- **Sekura shows "Connected" for any string when `SEKURA_URL` is unset**; Documents
  then appears in More and leads to a 503. *Observed.*
- **Long unbroken text breaks layouts**: on the Board it pushes pin and delete
  off-screen, so the notice cannot be removed. *Observed.*

**CalDAV / external calendars** *(code and scripts; no live server)*

- **Recurring events with a UTC `UNTIL` disappear.** `rrulestr` raises on naive
  `dtstart` + `UNTIL=…Z`; a blanket `except` hides it. This is the form RFC 5545
  requires for zoned events, so most bounded series are probably affected.
  (`external_event_service.py:87-101`) *Reproduced.*
- **Recurring events drift one hour across DST**, because the series is expanded in
  UTC. (`calendar_sync_service.py:101-107`) *Reproduced.*
- **EXDATE and RECURRENCE-ID are ignored**: cancelled instances still show, moved
  ones show at the old time. (`calendar_sync_service.py:264`)
- **Times are probably displayed offset by the viewer's UTC offset**: the API returns
  naive UTC with no `Z` and the client parses it as local. *(suspected)* The same bug
  is observed on Board timestamps (a 22:51 post shows 21:51).
- **Private-network CalDAV servers are rejected**, which blocks a LAN Nextcloud or
  Radicale, the likely setup for a self-hosted app, while the same blocklist lets
  through `[::ffff:127.0.0.1]`, `0.0.0.0` and CGNAT ranges.
  (`calendar_sync_service.py:24-48`)
- Full refetch of every calendar every 5 minutes (no sync token/etag); ten failures
  disable a connection permanently and re-enabling does not reset the counter.

**Security (all medium; none critical)**

- **Web Push endpoint is an unrestricted server-side POST with no timeout.** Any
  `https://` URL is accepted; `webpush()` runs with `timeout=None`. A tarpit endpoint
  hangs the reminder loop for every household until restart.
  (`routers/push.py:16-26`, `push_service.py:19-31`)
- **CalDAV SSRF filter is bypassable** (see above), check-then-connect so DNS
  rebinding works, and `last_error` categories act as an internal port oracle. Reuse
  `safe_fetch.py`'s approach.
- **A hostile or careless calendar can freeze the app.** `rule.between()` materialises
  every occurrence before the 200 cap: a `FREQ=SECONDLY` event three weeks old blocks
  the event loop 5 s per calendar view. (`external_event_service.py:83-96`)
  *Measured.*
- **Unauthenticated requests can stall the backend.** JWKS lookup is synchronous in an
  async dependency and refetches on every unknown `kid`. (`auth.py:65`)
- **Thumbnail cache skips the Sekura access check.** Global cache keyed by `file_id`
  alone; a hit returns before the caller's key is checked, and is never invalidated on
  delete, unshare or new version. (`sekura_service.py:430-438`)
- **Security headers are dropped on all `/api/` responses** (per-location
  `add_header` cancels inheritance), including document downloads.
  (`nginx/nginx.conf:33,47,61`)
- **Prod publishes port 8080 on all interfaces** in plain HTTP, bypassing the TLS
  proxy; no HSTS. (`docker-compose.prod.yml:37`)
- **Frontend container receives the whole `.env`** including `SECRET_KEY` and
  `SMTP_PASSWORD`. (`docker-compose.prod.yml:21`)
- JWT `exp` is validated only if present; add `options={"require": [...]}`.
  (`auth.py:66-72`)

**Ops**

- **`latest` can be published from any ref** (manual dispatch on a branch, or an
  `-rc` tag); prod pulls `latest` and runs migrations on start.
  (`build-and-push.yml:79,119,159`)
- **Image builds ignore `uv.lock`**, so the shipped dependency set differs from the
  tested one. This is the class of bug fixed in `68b4bb0`. (`backend/Dockerfile:3-5`)
- **Application logs below WARNING are discarded** and have no timestamp: no logging
  config exists, so "digest sent", "reminders sent" never reach `docker logs`.
  *Tested.*
- **Digest dedup and AI rate limit are in memory**: a restart in the digest hour
  re-sends to everyone; the "200/day" cap resets on restart and really allows about
  600 LLM calls (it counts turns, each makes up to three).
- **Backend probably never gets SIGTERM** (`sh -c 'alembic … && uvicorn …'` without
  `exec`), so every restart is a 10 s wait then SIGKILL. *(suspected)*
- **No backup before automatic migrations, no restore docs, `.env` not in the backup.**
  Losing `SECRET_KEY` makes every stored credential undecryptable. README's manual
  backup command probably fails (no `sqlite3` CLI in the image) and says a plain file
  copy of a WAL database is safe, which it is not.
- **Rate limiting keys on the proxy's IP** behind the recommended TLS proxy, so the
  whole household shares one bucket. (`nginx/00-rate-limit.conf:1`)
- **`alembic.ini` hardcodes the DB path** and ignores `DATABASE_URL`; changing the
  setting migrates a different file from the one the app opens.

### P2: medium

**Backend**

- Explicit `null` in PATCH bodies returns 500 for tasks, events, lists, items, cards
  and user (`contact_service` has the right pattern). *Reproduced.*
- PATCH with only `end_time` before the stored start is accepted; timezone offsets on
  input are silently dropped; mixing naive and aware returns 500.
- 29 Feb: yearly reminders stick on 28 Feb forever, the feed shows the birthday only
  in leap years, and the calendar hides it entirely in non-leap years.
- Deleting a task or event orphans its comments and `reminders_sent` rows.
- Calendar connections and feed tokens attach to an arbitrary household for
  multi-household users.
- Calendar feed URL is built from `request.base_url`; there is no `PUBLIC_URL` setting.
- Digest: UTC-only send hour, all-day events render as "00:00 – 23:59", "Nothing
  planned" is emailed daily, overdue tasks, birthdays and external events are missing.
- Reminder emails skip the `start_tls` handling that digests use; `SMTP_USE_TLS`
  defaults to `False` in code but `true` in `.env.example`.
- `ENVIRONMENT` defaults to `development` (enables `/docs`, SQL logging,
  test-digest endpoint).
- Model/migration drift: `HouseholdNotice` and `ReminderSent` are not registered in
  `models/__init__.py`, about 25 indexes exist only in migrations, and seven older
  tables lack the `ON DELETE CASCADE` their models declare. `alembic check` fails;
  the next autogenerate would propose dropping tables and indexes.
- Completing a list checks every item, losing what was actually bought.
- Unbounded inputs: comment content and mentions, push subscription fields, Sekura
  names, `avatar_url` scheme.

**Frontend**

- Three uncoordinated silent-renew callers; with refresh-token rotation this likely
  explains the "unexpected logouts" noted in `__root.tsx:46`. *(suspected)* Any
  refresh error, including being offline, triggers a login redirect.
- Upload, download and thumbnail requests bypass the token-refresh path.
- Offline is not supported despite the PWA label: no navigation fallback, `/config.js`
  is not cached so an offline start looks logged out, no cached data.
- Changing week leaves the selected day stale; the FAB then creates events on a hidden
  date. *Observed.*
- Shopping-list ticks are not optimistic (PATCH plus two refetches each), and other
  members' changes do not appear without navigating.
- "Complete list" does not invalidate `list-items`, so the detail shows 0% until
  reload. *Observed.*
- Push: sign-out leaves the subscription active, so the next user of that browser gets
  the previous user's notifications; no `pushsubscriptionchange` handler; a denied
  permission makes the button do nothing. One shared `vapid_claims` dict likely breaks
  a user's second device on a different push service.
- Invalid barcodes are saved and render as a blank white tile. *Observed.*
- Notices: single-tap delete, no author shown, line breaks lost. Comments: delete is
  an invisible but tappable button on touch; Enter sends so phones cannot add a line.
- Back button with a sheet open leaves the page; Escape does not close sheets.
- Post-login return URL is lost.
- Tokens including the offline refresh token live in `localStorage` (mitigated by
  `script-src 'self'` and no `dangerouslySetInnerHTML`; worth a conscious decision).

**Ops and hygiene**

- `.env.example` is missing `SEKURA_URL`, `DIGEST_*_HOUR`, the `VITE_OIDC_*` dev
  variables (dev login has an empty authority without them) and a way to generate
  VAPID keys; it references a plan doc that does not exist.
- Dev compose does not run migrations; `vite.config.ts` hardcodes the Docker backend
  host and a personal domain in `allowedHosts`.
- Actions pinned to tags not SHAs, no top-level `permissions`, no Dependabot, floating
  base images, no `.dockerignore`, build cache shared across three jobs.
- `npm audit`: one runtime finding (`seroval`, transitive, probably unreachable), plus
  critical dev-server issues in Vite 7.3.1 that matter because dev compose binds
  `0.0.0.0`. `npm audit fix` clears nearly all.
- Backup container installs packages on every start and still rsyncs a
  `/data/documents` directory that no longer exists.
- No LICENSE file (README says private, `package.json` says ISC).

### Test and code health

- **Backend coverage is 63%, unevenly spread.** AI, `safe_fetch`, contacts, birthdays
  and Sekura are at 84–95%. Digest is at 0%, CalDAV sync 13%, events 26%, households
  27%, tasks 30%, reminders 39%, and all three schedulers are untested. Those are the
  areas where the bugs above were found.
- Tests build the schema with `create_all` and foreign keys off, so cascades and
  migration-only indexes are never exercised.
- One test fails on Python 3.13 (`safe_fetch` charset fallback); CI uses 3.12.
- Frontend: strict TypeScript, clean typecheck, routes code-split, main chunk 159 kB
  gzip. No tests, no linter.
- Duplication worth removing: about 15 hand-copied bottom sheets beside an existing
  `BottomSheet`; near-identical create/edit pairs; the route guard pasted into every
  route; recurrence logic in four places; two SMTP senders. `settings.tsx` is 781
  lines holding about 12 components.
- Dead code: `stores/auth-store.ts`, three unused Sekura hooks, undefined `UploadFile`
  name in `sekura_service.py:214,285`.

### Documentation drift

`CLAUDE.md` and the README lag the code by three features. Missing: Board/notices,
comments with @mentions, web push, email reminders, the service worker, tables
`household_notices`, `comments`, `push_subscriptions`, `reminders_sent`, columns
`households.timezone` and `users.reminders_*`, `VAPID_*` and `DIGEST_*` settings, the
three background loops, and `PATCH /households/{id}`. CLAUDE.md lists document
versions, trash and shares endpoints that have no UI. README says images publish on
every push to main (they publish on tags) and gives compose instructions that no
longer match the file. `docs/plans/` holds 22 completed plans that read as current.

---

## Part 2: Recommended fix order

Grouped so each step is one coherent PR.

1. **CI first** (half a day): PR workflow running pytest, `tsc`, `vite build`,
   `alembic upgrade head` + `alembic check`; gate `latest` on real release tags; build
   from `uv.lock`. Everything after this lands with a safety net.
2. **Route guard and error handling** (frontend): one layout-level guard that
   distinguishes loading / error / empty; global mutation error toast and
   reset-on-success; send explicit `null` on edits. Fixes P0 #1, #2 and most silent
   failures.
3. **One recurrence engine.** Decide what "monthly" means (recommend: same day of
   month, clamped to month end, anchored to the original date), implement it once per
   language with shared test vectors, emit a matching RRULE in the feed, and make
   reminders use it. Add 29 Feb and DST cases. Fixes P0 #5 and five related findings.
4. **Timezone.** Write `households.timezone` at creation from the browser, expose it
   in Settings, use it for reminders, digests and "today"; serialise server timestamps
   with an explicit offset.
5. **Deployability:** template the CSP from `OIDC_ISSUER_URL`; fix the backup
   (read-write mount, `set -e`, integrity check, prune only on success, backup before
   migration); bind `127.0.0.1`; pass only needed env to the frontend; logging config;
   `exec uvicorn`; sync `.env.example`; restore docs.
6. **Member management:** remove member, leave, list/revoke invites, owner role;
   clean up feed token, connections and push subscriptions on removal.
7. **Hardening:** push endpoint allowlist + timeout; CalDAV through `safe_fetch`-style
   validation with an operator allowlist for LAN servers; lazy capped RRULE expansion
   in a thread; JWKS lookup off the event loop; thumbnail cache check; nginx header
   include; null-PATCH guard.
8. **CalDAV correctness:** timezone-aware expansion, EXDATE/RECURRENCE-ID, sync
   tokens, error-count reset. Needs a real server (Radicale in CI) to test against.
9. **PWA:** service-worker update flow, cache headers, navigation fallback, cached
   config.

---

## Part 3: Feature proposal

The existing roadmap's three phases (reminders + board, push, comments + mentions) are
all shipped. Its success metric was "every adult opens Nesto at least once a day
without being prompted." The proposal below is ordered by how directly each item
serves that, and weighted towards things the walkthrough reached for and did not find.

### Theme A: Finish what is there

Low-risk, mostly UI on top of existing APIs. I would do all of these before any new
module.

| Feature | Why | Size |
|---|---|---|
| **Household management**: members list with remove/leave, owner role, invite link + QR instead of a 36-character UUID, pending invites with revoke | Also closes the access-revocation gap (P0 #7) | M |
| **Reminders polish**: reopen/undo, "Mine" filter, due *time*, completion history for recurring items, overdue styling, show reminders on the calendar | Reminders are the most-used surface and the least forgiving | M |
| **Calendar views**: month and agenda views, Today button, edit/delete a single occurrence, recurrence end date and yearly in the UI (API already accepts both), location field | Week-only view is the calendar's main limit | M–L |
| **Lists**: quantity in the UI (API has it), optimistic ticks, reuse an archived list, duplicate hint, drag reorder | Shopping is the in-store, bad-signal use case | M |
| **Interactive Home**: tappable rows, tick a reminder and quick-add from Home, pinned notice, today's birthdays | Home is read-only today | S |
| **Board**: author and avatar, edit, line breaks, optional expiry | Already built, just thin | S |
| **Documents**: UI for folder rename/delete, versions, trash and shares (hooks or endpoints exist) | Backend is ahead of the UI | M |
| **Integration status**: Settings shows which of SMTP, push, Sekura, AI are actually configured; hide toggles that cannot work | Toggles are on by default with no SMTP | S |

### Theme B: Make it live and reliable

| Feature | Why | Size |
|---|---|---|
| **Live updates** via Server-Sent Events per household (invalidate React Query keys on change) | Two people shopping from one list is the core shared moment; SSE fits a single-worker FastAPI app and needs no new infrastructure | M |
| **Real offline** for lists and reminders: persisted query cache, queued mutations, offline banner | Makes the "PWA" claim true where it matters most | L |
| **In-app notification inbox** + per-type preferences | Mentions currently depend on push being granted; iOS users may have nothing | M |
| **Global search** across reminders, events, lists, contacts, cards, notices | Asked for in every module separately; SQLite FTS5 covers it | M |
| **Undo toast** for deletes and completes (soft delete with short TTL) | There is no undo anywhere and confirmations are subtle | M |

### Theme C: New modules

Ranked by fit with what Nesto already is.

1. **Chores and rotations** (M). Recurring tasks with a rotation across members
   ("bins: alternate weekly"), a fairness view, optional streaks. Builds directly on
   tasks + recurrence + reminders, and is the feature most likely to make a second
   adult open the app unprompted. Needs the recurrence engine fixed first.
2. **Meal planner** (M–L). A week grid of meals; each meal can hold a recipe; "add
   week to groceries" reuses the existing recipe extraction, bulk-add and recipe
   groups. The assistant can propose a week. Highest leverage on code already written.
3. **Shared expenses** (L). Who paid what, split rules, running balances, settle up,
   CSV export. Deliberately not budgeting or bank sync. New domain, so the largest
   item, but the most common reason households run a second app.
4. **Home inventory and maintenance** (M). Appliances with purchase date, warranty
   expiry, linked manual/receipt (a Sekura file id), and maintenance schedules that
   generate reminders ("boiler service yearly"). Ties documents, reminders and the
   assistant together.
5. **Pantry / staples** (S–M). Items you always keep, a "running low" tap that adds
   to the grocery list. A natural extension of the suggestions feature.
6. **Kiosk / wall display mode** (S). A read-only landscape dashboard (today, week,
   board, lists) for a kitchen tablet, using a household display token like the feed
   token. Cheap, and there is no desktop layout today.

### Theme D: Assistant

The assistant's propose-then-confirm design is the right one; extend its reach rather
than its autonomy.

- **Photo and voice input**: a school letter, invitation or receipt becomes event,
  reminder or expense proposals. Uses the existing proposal cards.
- **Ask about your household**: read-only questions over existing data ("when is the
  next bin day", "what's Lisa's address") with tools scoped to the household.
- **Smarter digest**: optional AI-written morning summary replacing the "Nothing
  planned" email, including overdue items, birthdays and external events.
- **More proposal types** as modules land: chores, meals, expenses, notices, loyalty
  cards from a photo.
- **Prerequisite:** persist the rate-limit counters and count per LLM call.

### Theme E: Interop and self-hosting

- **Two-way CalDAV** or, more simply, expose Nesto itself as a CalDAV/CardDAV
  collection so phones sync natively. Large; only after the sync correctness work.
- **Import/export**: vCard for contacts, ICS import for events, full household JSON
  export, backup download and restore from Settings.
- **Generic OIDC**: remove Authentik-specific claim assumptions, document Keycloak /
  Authelia / Pocket ID, add a dev login mode so the app can be tried without an IdP.
- **Multiple households** in the UI (switcher). The data model allows it and the API
  lets users create a second one that then becomes invisible; either support it or
  block it.
- **Outbound webhooks / Home Assistant** events (list completed, reminder due) for
  the self-hosting audience.
- **Admin page**: health, scheduler last-run times, backup status, version.
- **i18n**: locale is hardcoded to `en` and 12-hour times; Dutch is the obvious first
  addition.

### Sequence (revised after the decisions below)

| Release | Contents |
|---|---|
| **1. Stabilise** | Fix order steps 1–5 (CI, route guard and error handling, one recurrence engine with same-date monthly, timezone, backups and logging), plus the one-household constraint and a CLAUDE.md refresh |
| **2. Household and hardening** | Member management (remove, leave, invites), security hardening, Theme A quick wins (reminders polish, interactive Home, Board, integration status) |
| **3. Data layer** | Full offline (persisted cache, queued mutations, conflict rules, service-worker update flow) designed together with live updates and optimistic lists |
| **4. Daily use** | Calendar views, notification inbox, global search, undo |
| **5. New modules** | Chores and rotations, meal planner, shared expenses |
| **Later** | Inventory and maintenance, pantry, assistant photo input, import/export, kiosk mode, Dutch locale, CalDAV correctness and two-way sync |

### Decisions (2026-12-23)

1. **"Monthly" means same date**, clamped to month end and anchored to the original
   date. One engine, used by the calendar, feed, digest and reminders.
2. **One household per user.** `POST /households` and join are refused for a user who
   already belongs to one; leaving comes with member management. The household
   switcher is dropped, and the "arbitrary household" findings are resolved by the
   constraint rather than by adding a `household_id` parameter.
3. **Nesto is not meant for others to deploy.** See "Effect on priorities" below.
4. **Offline is full**: reads and queued writes for lists and reminders at least, with
   calendar, contacts and cards readable offline.
5. **Shared expenses are in scope.**

### Effect on priorities

- **Drops to low:** the hardcoded OIDC domain in the CSP (P0 #3; it works for this
  deployment, though templating it is still a ten-minute fix worth doing if the issuer
  ever moves), generic OIDC support, dev login mode, LICENSE, README install accuracy,
  `.env.example` completeness, supply-chain pinning, personal hostnames in the repo.
- **Unchanged:** everything that protects this deployment's own data and uptime:
  backups, CI on PRs, `latest` gating, lockfile builds, logging, port binding, the
  security findings, member removal.
- **Moves up:** offline. It shapes the frontend data layer (persisted cache, mutation
  queue, conflict handling), so it should be designed before live updates and before
  the new modules are built on top, not retrofitted after.
- **Removed:** multi-household switcher, admin page for third-party operators.
- **CLAUDE.md** still needs updating: it is the one doc that matters for a
  single-owner project, since it steers every future coding session.

### Progress

- **Release 1 (Stabilise): done.**
- **Release 3 (Offline and live updates): done.** `VERSION` is 1.11.0; the image build
  publishes it and creates the tag when this branch is merged into `main`.
  - Works offline: the app opens without a connection and shows what it last loaded, and
    everyday data is loaded ahead of time. Reminders, lists and items, events and Board notes
    can be added, changed, ticked and deleted offline; the changes are sent in order when the
    connection is back and survive closing the app.
  - Live: a change by one person shows up on the others' screens within a second.
  - Not offline yet: contacts, birthdays, cards, comments, documents, the assistant and
    settings need a connection (they say so). So do adding a recipe or suggestions to a list.
  - Known limits: if two people change the same thing while one is offline, the change that
    reaches the server last wins. Ticking the same recurring reminder twice while offline
    counts once. Live updates rely on the backend running as a single worker.
- **Release 2 (Household and hardening): done.** Member management,
  invites with links and QR, the hardening items in fix-order step 7, reminders
  undo/reopen/Mine/overdue, interactive Home, Board author/edit/line breaks, and
  integration status in Settings.
- Left out of release 2 on purpose: a due *time* for reminders and completion history
  (both need schema and reminder-timing design, better done with the calendar work in
  release 4), note expiry on the Board, and persisting the AI rate limit across
  restarts. CalDAV connections still connect by host name after the address check, so
  DNS rebinding is narrowed, not closed.
- **Release 4 (Calendar, search, inbox, undo): done.** Month and agenda views, Today,
  event location, removing or changing a single occurrence of a series, household-wide
  search, a notification inbox that works without push, and Undo on deletes.
- **Release 5 (Chores, meals, expenses): done.** `VERSION` is 1.12.0. Repeating reminders
  can rotate between people with a who-did-what count; a weekly meal plan that can put a
  recipe's ingredients on a list; shared expenses with equal or exact splits, balances,
  settle-up suggestions, paybacks, CSV export and a household currency.
  Left out on purpose: per-type notification preferences, offline use of meals and
  expenses, budgets, receipts, bank sync.
