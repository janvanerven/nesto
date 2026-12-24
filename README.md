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
- An [Authentik](https://goauthentik.io/) instance (or any OIDC provider)

## Setup

### 1. Configure Authentik

Create an **OAuth2/OpenID Provider** in Authentik:

1. Go to **Applications > Providers > Create** and choose **OAuth2/OpenID Provider**
2. Set **Client type** to **Public** (the SPA uses PKCE, no client secret needed)
3. Set the **Redirect URI** to `https://your-nesto-domain.com/callback`
4. Under **Advanced Protocol Settings**, ensure these scopes are included: `openid`, `email`, `profile`, `offline_access`
5. Create an **Application** and link it to the provider
6. Note down the **Client ID** and **Issuer URL** (found under the provider's OpenID Configuration URL, typically `https://auth.example.com/application/o/your-app/`)

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your values:

```env
# OIDC / Authentik (single provider, shared by backend + frontend)
OIDC_ISSUER_URL=https://auth.example.com/application/o/nesto/
OIDC_CLIENT_ID=your-client-id
OIDC_REDIRECT_URI=https://nesto.example.com/callback

# App
SECRET_KEY=          # Generate with: python -c "import secrets; print(secrets.token_urlsafe(64))"
DATABASE_URL=sqlite+aiosqlite:///./data/nesto.db
CORS_ORIGINS=["https://nesto.example.com"]
ENVIRONMENT=production

# SMTP for email digests (optional)
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=your-email@example.com
SMTP_PASSWORD=your-smtp-password
SMTP_FROM=nesto@example.com

# Céleste, the household's assistant service (optional, see below)
CELESTE_URL=

# Avizo, the shared notification center (optional, see below)
AVIZO_URL=
AVIZO_KEY=
NESTO_URL=
```

#### Avizo (optional)

[Avizo](https://github.com/janvanerven/avizo) is the notification center the household's apps
share. With it set up, everything Nesto tells a person (a reminder that is due, an event about to
start, a mention, a new note on the board) is also sent to them in Avizo, and the bell on Home
becomes Avizo's: one place for the notifications of every app.

1. In Avizo, sign in as an administrator, open **Systems** and register a system called Nesto.
   Avizo shows its key once.
2. Set `AVIZO_URL` (for example `https://avizo.example.com`) and `AVIZO_KEY` in `.env`, and
   `NESTO_URL` to the address people use for Nesto in the browser.
3. Restart. Nesto tells Avizo its name, address and icon by itself; the address is what lets it
   show the bell.

- Only the address in `AVIZO_URL`: `https`, no path. The frontend and nginx containers stop when
  it is not valid. The key stays on the server and never reaches the browser.
- Both must be `https` on the same site, such as `nesto.example.com` and `avizo.example.com`,
  or the bell asks you to sign in however often you do.
- People are found by the user ID of their sign-in. For the same person to have the same ID in
  both apps, the two providers in Authentik must use the same *Subject mode*.
- Reminders and events about to start are sent as `high` priority, mentions as `normal`, new
  notes as `low`.
- Nesto's own inbox and push notifications keep working. When Avizo doesn't answer, nothing is
  lost: the notification is still in Nesto's inbox, which is also the bell you see offline.

#### Céleste (optional)

Set `CELESTE_URL` to the address of your Céleste service, for example
`https://celeste.example.com`, and Home and More open her page. Nesto has no assistant of its own: without this setting there is none.
There she works with the agent she keeps for Nesto: it reads the household and proposes changes,
and nothing changes without a yes. The conversation stays while you move between pages.
Leave it empty and nothing changes.

- Only the address: `https`, no path. The frontend and nginx containers stop with a message
  when it is not valid. (In development, `VITE_CELESTE_URL` may also be `http` on your own
  machine.)
- Céleste must have `NESTO_URL` set to the address people use for Nesto in the browser.
- Both must be `https` on the same site, such as `nesto.example.com` and `celeste.example.com`.
  Otherwise she can't sign anyone in inside Nesto.
- Céleste answers only on the home network. Away from home, Nesto says she can't be reached.
- After you change the setting, a device that already had Nesto open may need to load it twice.

### 3. Run

**Development** (hot reload, ports 8000 + 5173):

```bash
docker compose up
```

**Production** (nginx on port 8080):

```bash
docker compose -f docker-compose.prod.yml up -d
```

The production setup runs:
- **Backend** — FastAPI with auto-migration on startup
- **Frontend** — Static build served by nginx
- **nginx** — Reverse proxy on port 8080 with security headers (CSP, X-Frame-Options, etc.) and rate limiting
- **backup** — Daily verified SQLite backup with 7-day retention (see [Backups](#backups))

### 4. Reverse proxy (recommended)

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
for you. A merge that does not bump `VERSION` only moves `latest`. Set `NESTO_VERSION=1.4.0` in
`.env` to pin production to a release instead of following `latest`.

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
    config.py          # Environment config with validation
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
  40-frame-src.sh      # Run at container start: which pages may be shown in a frame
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

- **`.env`, in particular `SECRET_KEY`.** It encrypts the stored CalDAV, Sekura and AI credentials.
  Without it those have to be entered again after a restore. Keep a copy somewhere else.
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
# Start dev containers (hot reload)
docker compose up

# Run backend tests
docker compose exec backend pytest tests/ -v

# Run frontend unit tests
cd frontend && npm test

# Access API docs (dev only)
open http://localhost:8000/docs
```

## License

Private project.
