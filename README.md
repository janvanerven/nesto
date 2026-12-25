# Nesto

Self-hosted household management app. Mobile-first PWA.

Manage your household's reminders, calendar, and shopping lists — all in one place. Invite family members, assign tasks, and stay organized together.

## Features

- **Reminders** — Tasks with due dates, priorities, recurrence, assignees and comments
- **Calendar** — Week view, recurring and multi-day events, birthdays, external CalDAV calendars, `.ics` feed
- **Lists** — Groceries, wishlists and packing lists with check-off, suggestions and recipe import
- **Board** — Household notice board with pinned notes
- **Contacts and birthdays** — Addresses, people and birthdays in one address book
- **Loyalty cards** — Barcodes and QR codes for store cards
- **Documents** — Browse and upload to a Sekura document vault
- **Assistant** — Optional: Céleste, a separate service, looks things up in the household and proposes reminders, events, list items and contacts (nothing changes without a yes). Nesto has no assistant of its own; it only reads recipes, with the household's OpenRouter key
- **Notifications** — Email reminders and digests (SMTP), web push, in the household's own time zone
- **Households** — One household per person, joined via single-use invite codes
- **Dark mode** — System preference detection with manual override
- **PWA** — Installable on mobile; needs a connection (offline support is planned)

## Tech Stack

| Layer | Stack |
|-------|-------|
| Backend | FastAPI, SQLAlchemy 2.0 (async), SQLite (WAL), Alembic, PyJWT |
| Frontend | React 19, TypeScript, TanStack Router, TanStack Query, Tailwind CSS v4, Framer Motion |
| Auth | OIDC via [Authentik](https://goauthentik.io/) with JWT/JWKS validation |
| Infra | Docker Compose, nginx reverse proxy |

## Prerequisites

- Docker and Docker Compose
- For everyday use: an [Authentik](https://goauthentik.io/) instance (or any OIDC provider) for
  people to sign in with

## Setup

Nesto needs `docker-compose.prod.yml` and one variable, `SECRET_KEY`. Everything else is set in
Nesto itself.

### 1. Start

`SECRET_KEY` seals the credentials Nesto stores. It lives in the environment, not beside the data
it protects. Put it in a file named `.env` next to the Compose file, then start:

```bash
echo "SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" >> .env
chmod 600 .env
docker compose -f docker-compose.prod.yml up -d
```

Keep a copy of the key somewhere else than the data and its backups, and never change it
(see [Backups](#backups)).

This runs:
- **backend** — FastAPI, with auto-migration on startup
- **frontend** — the built app, served by nginx
- **nginx** — reverse proxy on port 8080 with security headers (CSP, X-Frame-Options, etc.) and rate limiting
- **backup** — daily verified SQLite backup with 7-day retention (see [Backups](#backups))

### 2. Sign in with the backup code

While Nesto has no sign-in provider, the backend prints a backup code in its log at every start:

```bash
docker compose -f docker-compose.prod.yml logs backend
```

Open Nesto, enter the code on the sign-in page, and you are on the set-up page.

- The code is new after every start, works for 24 hours, and is never written anywhere but the
  log. Five wrong tries from one address lock that address out for fifteen minutes.
- It opens the settings of Nesto as a whole and nothing else. It is not a person: it can't see
  or change anyone's household.
- It only exists until single sign-on is set up. With a provider in effect, no code is printed
  and signing in with one is refused.

### 3. Set up single sign-on

Create an **OAuth2/OpenID Provider** in Authentik:

1. Go to **Applications > Providers > Create** and choose **OAuth2/OpenID Provider**
2. Set **Client type** to **Public** (the app uses PKCE, no client secret needed)
3. Set the **Redirect URI** to `https://your-nesto-domain.com/callback`
4. Under **Advanced Protocol Settings**, ensure these scopes are included: `openid`, `email`, `profile`, `offline_access`
5. Create an **Application** and link it to the provider

Then, at the bottom of Nesto's set-up page under **Single sign-on**, enter Nesto's own address, the
provider's address (the issuer, typically `https://auth.example.com/application/o/your-app/`) and
the client ID. Nesto asks the provider whether it answers there before it saves, so a typing
mistake in the address is not saved. Saving ends set-up: the sign-in page now has a **Sign in**
button, and the backup code no longer works.

Sign in and make your household. The owner of the first household made in Nesto is the one who
can change these settings from then on.

Nesto knows people by the ID the provider gives them. If you later point Nesto at another
provider, everyone arrives as someone new, without their household.

#### When nobody can sign in

If the saved provider turns out wrong (a wrong client ID, say) and nobody can sign in to correct
it, take it away from the container and restart:

```bash
docker compose -f docker-compose.prod.yml exec backend python -m app.reset_sign_in
docker compose -f docker-compose.prod.yml restart backend
```

Only the saved provider is removed; households and all other settings stay. With no provider,
the backend prints a backup code again, and you set single sign-on up as in step 2. When the
provider is merely down for a while, wait for it: there is no other way in.

(A setup that still has `OIDC_*` in its environment corrects them there instead.)

### 4. Everything else

The owner of the first household finds **Nesto as a whole** at the bottom of Settings (and it is
all on the set-up page too). Nothing there needs a restart.

| Setting | What it does |
|---------|--------------|
| Single sign-on | The provider people sign in with, and Nesto's own address |
| Avizo | Address and key of the shared notification center (see below) |
| Céleste | Address of the assistant service (see below) |
| Sekura | Address of the document vault; each person then connects their own key |
| Email | The mail server for reminders and digests, and the hours digests go out |
| Calendar servers at home | CalDAV servers on the home network that calendar sync may connect to. Servers on the internet need no entry |

Nesto makes the keys for push notifications itself at first start.

#### Avizo (optional)

[Avizo](https://github.com/janvanerven/avizo) is the notification center the household's apps
share. With it connected, everything Nesto tells a person (a reminder that is due, an event about to
start, a mention, a new note on the board) is also sent to them in Avizo, and the bell on Home
becomes Avizo's: one place for the notifications of every app.

1. In Avizo, sign in as an administrator, open **Systems** and register a system called Nesto.
   Avizo shows its key once.
2. In Nesto, under **Settings > Avizo**, paste Avizo's address (for example
   `https://avizo.example.com`) and the key, and choose **Connect Avizo**. Nesto checks both with
   Avizo and tells it its name, address and icon; the address is what lets it show the bell.
3. **Send a test** sends you a notification through Avizo.

- The key is sealed in the database and never reaches the browser.
- Both must be `https` on the same site, such as `nesto.example.com` and `avizo.example.com`,
  or the bell asks you to sign in however often you do.
- People are found by the user ID of their sign-in. For the same person to have the same ID in
  both apps, the two providers in Authentik must use the same *Subject mode*.
- Reminders and events about to start are sent as `high` priority, mentions as `normal`, new
  notes as `low`.
- Nesto's own inbox and push notifications keep working. When Avizo doesn't answer, nothing is
  lost: the notification is still in Nesto's inbox, which is also the bell you see offline.

#### Céleste (optional)

Under **Settings > Céleste**, enter the address of your Céleste service, for example
`https://celeste.example.com`, and Home and More open her page. Nesto has no assistant of its own: without this setting there is none.
There she works with the agent she keeps for Nesto: it reads the household and proposes changes,
and nothing changes without a yes. The conversation stays while you move between pages.

- Only the address, no path.
- Céleste must have `NESTO_URL` set to the address people use for Nesto in the browser.
- Both must be `https` on the same site, such as `nesto.example.com` and `celeste.example.com`.
  Otherwise she can't sign anyone in inside Nesto.
- Céleste answers only on the home network. Away from home, Nesto says she can't be reached.
- After you change the address, reload Nesto (Settings offers a button). The page's security
  policy names the addresses it may show in a frame, and is set when the page loads.

### Coming from an older version

Older versions were set up with an `.env` file. Nothing breaks: a variable that is still given to
the backend wins over what is saved, and Settings shows that setting as read-only ("Set in the
environment").

1. Update the images **with the Compose file and `.env` you have** (`pull`, then `up -d`). At this
   start Nesto copies the settings the environment holds into its own, and lists what it took over
   in the backend's log.
2. Replace your Compose file with the current `docker-compose.prod.yml`, which gives the backend
   only `SECRET_KEY`. **Keep the `SECRET_KEY` line in `.env` exactly as it is**; everything else
   can go, except `NESTO_VERSION` and `NESTO_BIND` if you use them. Start again. Everything is now
   changed in Settings.

`SECRET_KEY` stays where it was, so the stored credentials stay readable whichever step comes
first. Skipping step 1 only means the settings are not taken over: Nesto then starts without
single sign-on and you enter them again, as in a new setup.

`.env.example` lists every variable Nesto still reads.

### Reverse proxy (recommended)

In production, put nginx behind a reverse proxy that handles TLS. Example with an external nginx or Caddy:

```nginx
server {
    listen 443 ssl;
    server_name nesto.example.com;

    ssl_certificate     /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

Or with Caddy (automatic TLS):

```
nesto.example.com {
    reverse_proxy localhost:8080
}
```

## Container Images

Multi-arch images (amd64 + arm64) are built by GitHub Actions every time a pull request is merged
into `main`, after the test suite passes:

```
ghcr.io/janvanerven/nesto/backend
ghcr.io/janvanerven/nesto/frontend
ghcr.io/janvanerven/nesto/nginx
```

The version comes from the `VERSION` file. To cut a release, bump it in the pull request: after the
merge the images are published as `1.4.0`, `1.4` and `latest`, and the git tag `v1.4.0` is created
for you. A merge that does not bump `VERSION` only moves `latest`. Put `NESTO_VERSION=1.4.0` in a
file named `.env` next to the Compose file to pin production to a release instead of following
`latest`.

## Upgrading

```bash
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

Migrations run automatically when the backend starts. If the schema is about to change, the backend
first saves a snapshot of the database to `pre-migration/` inside the data volume (the last three are
kept), so a bad migration can be undone by restoring that file.

## Project Structure

```
backend/
  app/
    main.py            # FastAPI app, CORS, background scheduler
    config.py          # What the environment may give; the key kept in the data folder
    auth.py            # JWT/JWKS validation via PyJWT, user auto-upsert
    database.py        # Async SQLAlchemy + SQLite pragmas
    models/            # ORM models
    schemas/           # Pydantic request/response schemas
    routers/           # API routes
    services/          # Business logic
  alembic/             # Database migrations

frontend/
  src/
    routes/            # File-based routes (TanStack Router)
    api/               # API client + React Query hooks
    components/        # UI components (sheets, cards, nav)
    stores/            # Zustand stores (auth, theme)
    utils/             # Recurrence expansion
    styles/            # Tailwind theme (light/dark)

nginx/
  nginx.conf           # Production reverse proxy config
  page-policy.conf     # The parts of the CSP that follow the settings (asked of the backend)
```

## API

All endpoints are prefixed with `/api/`. Protected routes require a Bearer token.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/auth/me` | Current user |
| PATCH | `/api/auth/me` | Update profile |
| GET | `/api/households` | List households |
| POST | `/api/households` | Create household |
| POST | `/api/households/join` | Join via invite code |
| POST | `/api/households/{id}/invite` | Generate invite code |
| GET | `/api/households/{id}/members` | List members |
| GET/POST | `/api/households/{id}/tasks` | List/create reminders |
| PATCH/DELETE | `/api/households/{id}/tasks/{taskId}` | Update/delete reminder |
| GET/POST | `/api/households/{id}/events` | List/create events |
| PATCH/DELETE | `/api/households/{id}/events/{eventId}` | Update/delete event |
| GET/POST | `/api/households/{id}/lists` | List/create shopping lists |
| PATCH/DELETE | `/api/households/{id}/lists/{listId}` | Update/delete list |
| POST | `/api/households/{id}/lists/{listId}/complete` | Archive list |
| GET/POST | `/api/households/{id}/lists/{listId}/items` | List/add items |
| PATCH/DELETE | `/api/households/{id}/lists/{listId}/items/{itemId}` | Update/delete item |
| GET | `/api/health` | Health check |

## Database

SQLite with WAL mode, managed via Alembic migrations. In production, migrations run automatically on container startup.

Data is stored in a Docker volume (`nesto-data`) mounted at `/app/data/`.

### Backups

The `backup` service writes a verified copy of the database to `./backups/` once a day and keeps
seven days. It uses SQLite's online backup API, which is safe while the app is running. A plain
file copy of the database is **not** safe: in WAL mode recent writes live in a separate file.

- Each backup is integrity-checked before it replaces anything; old backups are only removed after
  a new one succeeds.
- `docker compose -f docker-compose.prod.yml ps` shows the backup service as unhealthy when the
  newest backup is more than 26 hours old.
- Take one on demand: `docker compose -f docker-compose.prod.yml exec backup python -m app.backup once`

Two things the database backup does **not** contain:

- **The key, `SECRET_KEY` in `.env`.** It seals the stored CalDAV, Sekura, OpenRouter, Avizo and
  mail credentials and the push keys. It is in the environment and never in the data volume or its
  backups, so that a copy of the data alone opens none of them. Back the two up separately: the
  data with the backups, the key somewhere else (a password manager, for instance). To restore,
  put the database back and start with the same `SECRET_KEY`. Without the key those credentials
  have to be entered again (and people have to switch push notifications on again).
- **Documents.** They live in Sekura, not in Nesto.

`./backups/` is on the same disk as the database. Copy it off the machine (rsync, restic, ...) if
losing the host should not mean losing the data.

### Restoring

```bash
docker compose -f docker-compose.prod.yml stop backend backup
docker compose -f docker-compose.prod.yml run --rm --no-deps -v "$PWD/backups:/backup:ro" \
  --entrypoint sh backend -c 'rm -f data/nesto.db-wal data/nesto.db-shm && cp /backup/nesto-YYYYMMDD-HHMMSS.db data/nesto.db'
docker compose -f docker-compose.prod.yml up -d
```

## Development

```bash
# Start dev containers (hot reload): backend on :8000, Vite on :5173.
# Needs one line in .env: SECRET_KEY=<a long random string> (see .env.example)
docker compose up
docker compose exec backend python -m alembic upgrade head   # first time, and after pulling
docker compose logs backend                                    # the backup code, until single sign-on is set up

# Run backend tests
docker compose exec backend pytest tests/ -v

# Run frontend unit tests
cd frontend && npm test

# Access API docs (dev only)
open http://localhost:8000/docs
```

## License

Private project.
