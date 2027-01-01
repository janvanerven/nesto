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
mistake in the address is not saved. Saving ends set-up: people now sign in through the provider,
and the backup code no longer works.

From then on, opening Nesto while the provider still knows you takes no button: you go there and
come back to the page you asked for. **Sign out** in Nesto signs you out of Nesto on this device,
not of the provider or your other apps, and Nesto's own sign-in page then stays until you sign in
again. It also stays when signing in did not work, and at
`https://your-nesto-domain.com/?signin=manual`.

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
all on the set-up page too). [Kluzo](#kluzo-optional) can make others an administrator of it. Nothing there needs a restart.

| Setting | What it does |
|---------|--------------|
| Single sign-on | The provider people sign in with, and Nesto's own address |
| Avizo | Address and key of the shared notification center (see below) |
| Céleste | Address of the assistant service (see below) |
| Access tokens | The provider another service's tokens come from, and the two groups that may read and change (see [For Céleste](#for-céleste)). Off until filled in |
| Sekura | Address of the document vault; each person then connects their own key |
| Email | The mail server for reminders and digests, and the hours digests go out |
| Calendar servers at home | CalDAV servers on the home network that calendar sync may connect to. Servers on the internet need no entry |
| Kluzo | Optional: the household's authorisation service, to compare with (see below) |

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
- Other systems in Avizo can listen in: see [Telling her](#telling-her).
- Nesto's own inbox and push notifications keep working. When Avizo doesn't answer, nothing is
  lost: the notification is still in Nesto's inbox, which is also the bell you see offline.

#### Céleste (optional)

Under **Settings > Céleste**, enter the address of your Céleste service, for example
`https://celeste.example.com`, and Home and More open her page. Nesto has no assistant of its own: without this setting there is none.
There she works with the agent she keeps for Nesto: it reads the household and proposes changes,
and nothing changes without a yes. The conversation stays while you move between pages.

- Only the address, no path.
- Céleste must have `NESTO_URL` set to the address people use for Nesto in the browser.
- For her to read and change anything, set up **Access tokens**: see [For Céleste](#for-céleste).
- Both must be `https` on the same site, such as `nesto.example.com` and `celeste.example.com`.
  Otherwise she can't sign anyone in inside Nesto.
- Céleste answers only on the home network. Away from home, Nesto says she can't be reached.
- After you change the address, reload Nesto (Settings offers a button). The page's security
  policy names the addresses it may show in a frame, and is set when the page loads.

#### Kluzo (optional)

Kluzo keeps track of who may do what across the household's apps. In Nesto you connect the two
and compare: what people may do here is still decided by Nesto's own rules. One thing Kluzo adds
while **Compare with Kluzo** is on: whoever has the role Administrator for Nesto there can change
**Nesto as a whole**, except single sign-on, access tokens and Kluzo itself. Those decide who gets
in, so they stay with the owner of the first household. That role gives nothing in a household.

Nesto needs a Kluzo
that leaves sign-in alone when it takes over an app's client (from commit `c07c856`).

Approving changes nothing about who can sign in, for how long, or where sign-in returns to. That
changes only if someone chooses **Let Kluzo decide who may open Nesto** in Kluzo. From then on
only people who were given that there can sign in, and Nesto gives it to nobody, so give it to
everyone in your households first.

1. Under **Settings > Kluzo** (not on the set-up page), enter Kluzo's address as Nesto can reach
   it, and choose **Ask to connect**. Nesto needs its own https address first (under Single
   sign-on).
2. In Kluzo, find Nesto under **Requests**, check that it shows the same code as Nesto, and
   approve it. What Kluzo does with the sign-in is in [the design note](docs/plans/2026-12-26-kluzo.md).
3. Switch **Compare with Kluzo** on. Nesto tells Kluzo which households there are and who is in
   them (IDs only), asks Kluzo after each thing it has allowed, and lists where Kluzo says no. Of
   households other than your own the list shows only numbers.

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

## For Céleste

Céleste has one shape for every app of the household: "What an app offers
Céleste", `docs/app-contract.md` in her repository.
[`docs/celeste-contract.md`](docs/celeste-contract.md) says which parts of it
Nesto meets and where it goes its own way. This is how it works.

### Access tokens

Another service can ask Nesto for a person by sending
`Authorization: Bearer <token>` with an access token that Authentik issued for
that person (for Céleste: by token exchange, RFC 8693). It works for the API
and for `/mcp`. **It is off until it is set up under Settings > Access tokens**,
and then a token does two things and no more: it reads a fixed list, and for
people in a second group it adds to a shorter one.

**A second provider in Authentik, for tokens alone.** Nesto's app in the browser
is a public client: it sends the token of the provider people sign in with on
every request. So a token for *that* provider is a person signed in, and Nesto
cannot tell who holds it. Access tokens therefore come from a provider of
their own:

1. In Authentik, make a second OAuth2/OpenID provider and application for
   Nesto, for example `nesto-celeste`, with the same *Subject mode* as the one
   people sign in with (a person must have the same `sub` in both). Under
   *Federated OIDC Providers*, name Céleste's provider. Bind the application
   to the people who may be asked for.
2. Make two groups there, or choose two you have: one whose members a token may
   **read** for, one whose members it may also **change** for. The `profile`
   scope puts `groups` in the token.
3. In Nesto, under **Settings > Access tokens**, enter that provider's address
   and client ID and the two group names. Nesto asks the provider's discovery
   before it saves, and refuses the provider people sign in with.
4. In Céleste's settings, give Nesto's client ID as the new provider's.

- *Groups that may read*: a token with one of these may read. While it is
  empty, or no provider is named, **no token is accepted**.
- *Groups that may also change*: a token with one of these **and** one of the
  first may also change. While it is empty, no token changes anything.

The token is signed with `RS256` by that provider, `aud` holds its client ID,
and it carries `sub`, `iat`, `exp` and `groups`. The person is found by `sub`,
as at sign-in, and sees their own household and no other. `act.sub`, when it is
there, names who asks for the person; the log keeps it with every change a
token makes (never what was changed). A token makes nobody known here and
leaves no trace: no user is made, no name or last sign-in is updated.

Authentik decides who gets a token, and the two groups are all there is: in or
out, and whether things may be changed. Nesto adds no roles of its own.

**What a token may ask** is two closed lists in `backend/app/token_auth.py`;
a route that is on neither is closed to tokens, and a test fails when a new
route is on no list.

| | |
|---|---|
| Reads | the household and its members, search, reminders, events, events from connected calendars, lists and their items, the board, meals, the address book, birthdays |
| Changes (second group) | adds a reminder, an event, a list, one or several list items, a birthday, a person, an address; changes a person or an address in the address book |
| Never | any delete; everything under `/documents`; sharing and the calendar feed; members, invites, ownership, making or leaving a household; the profile; sign-in, keys and connections (Sekura, calendars, push); every setting; exports; reading a recipe from the web or a link on a list; anything else that is not above (expenses, cards, comments, the inbox, completing or editing a reminder) |

A person signed in may do what they always could; none of this touches the app.

> **Upgrading from before 1.16: this closes what Céleste could do, on purpose.**
> Until now Céleste traded for a token of the provider people sign in with.
> Nesto took that for the person themselves, so it could do **everything** the
> person can: delete, read and share documents, remove members, change
> settings. After the upgrade:
>
> - A token that says it was made for another party to act with (an `act`
>   claim, or an `azp` that is not Nesto's own client) is refused with 403 on
>   every route. Nothing is open "as before".
> - **Nesto cannot see every such token.** Whether a traded token carries
>   those claims is up to Authentik. So also do this, once: in Authentik, on
>   the provider people sign in to Nesto with, **remove Céleste's provider
>   from *Federated OIDC Providers***. Then no token of that provider can be
>   had by trading at all. Until you do, treat the old way as open.
> - Céleste reaches Nesto again once the four steps above are done. Until
>   then she is told 401 or 403 and says she can't reach Nesto. People notice
>   nothing in the app.
> - What she could do before and can't now, with everything set up: complete,
>   edit or delete anything; touch documents, cards, expenses, comments or
>   the inbox; anything about members, households, the profile or settings.
>   She keeps every read and every change she used, and gains `GET
>   …/birthdays` and adding several list items at once.

### MCP server

`/mcp` (and `/mcp/`) speaks the [Model Context Protocol](https://modelcontextprotocol.io/)
over streamable HTTP, at the app's own address, for an access token and nothing
else: someone signed in gets 401 there. Every tool is one route of the two
lists, and calling it asks that route inside the app with the token the call
came with. So the API is the lock: MCP opens nothing of its own.

| Tool | Asks (under `/api/households/{household_id}` but for the first) |
|---|---|
| `list_households` | `GET /api/households` |
| `list_members` | `GET /members` |
| `search` (`q`) | `GET /search` |
| `list_reminders` (`status`, `limit`, `offset`) | `GET /tasks`, as `{"result": [...], "more": true}` |
| `list_events` (`start`, `end`) | `GET /events` |
| `list_external_events` (`start`, `end`) | `GET /external-events` |
| `list_lists` (`status`) | `GET /lists` |
| `list_items` (`list_id`) | `GET /lists/{list_id}/items` |
| `list_notices` (`limit`, `offset`) | `GET /notices`, as `{"result": [...], "more": false}` |
| `list_meals` (`start`, `end`) | `GET /meals` |
| `list_contacts` | `GET /contacts` |
| `list_birthdays` | `GET /birthdays` |
| `add_reminder`, `add_event`, `add_list`, `add_birthday`, `add_person`, `add_address` | `POST /tasks`, `/events`, `/lists`, `/birthdays`, `/contacts/people`, `/contacts/addresses` |
| `add_list_item`, `add_list_items` (`list_id`) | `POST /lists/{list_id}/items`, `…/items/bulk` |
| `change_person` (`person_id`), `change_address` (`address_id`) | `PATCH /contacts/people/{person_id}`, `/contacts/addresses/{address_id}` |

Every tool but `list_households` takes `household_id`. The reading tools are
marked `readOnlyHint: true`. `tools/list` shows a token what it may call:
without a group that may change, the ten changing tools are not there, and
calling one anyway is the API's 403. Results are `structuredContent`, the same
JSON as the API gives, with the app's own ids: texts that never change. A
list comes as `{"result": [...]}`. Two lists are cut off at a limit, reminders
(100, at most 500) and the board (20, at most 100): those say `more`, and
`offset` gives the rest. The API says the same in an `X-More` header. Every
other list is whole, but search, which gives the best eight of each kind. No
session is kept; every request is judged by the token it brings. `GET` and
`DELETE` on `/mcp` answer 405.

### Changing something: `dry_run`, `request_id`, `expect`

The ten changing routes take three things beside their own body. **A call with
none of them answers as it always did**: the thing itself, with 201 or 200.

A new thing is named by the caller: with any of the three, send its `id`, a
UUID you make (for `add_list_items`, one for each item). An id that is there
already adds nothing, for everyone and for good.

**`dry_run: true`** changes nothing and answers with the preview:

```json
{"dry_run": true,
 "items": [{"id": "<the id you sent>",
            "lines": ["Bins out", "Due 1 March 2027", "For Sanne", "Every 2 weeks"],
            "state": "314064c00edf246b",
            "reminder": {"id": "…", "title": "Bins out", "due_date": "2027-03-01", "status": "pending", "…": "…"},
            "alike": ["<id of an open reminder with the same title>"]}],
 "targets": [], "undoable": true, "failed": [], "skipped": []}
```

- `lines` are the app's own words for the thing, ready for a card.
- Beside them the thing itself, as reading it would give it: `reminder`,
  `event`, `list`, `item` (with its `list`, and `group`: the list's id),
  `birthday`, `person` (with the `address` it is put at), `address` (with
  `moving`: the people who move there). A change to a contact has `changes`:
  `{"phone": {"from": "0612", "to": "0699"}}`, and lines such as
  `Phone: 0612 → 0699`.
- `alike` holds the ids of what is there already and looks the same: an open
  reminder of that title, an event of that title at that moment, a list of
  that name, an open item of that name on that list, a person of that name,
  an address of that name or at that street and postcode. At most five. No
  reason to refuse; the person decides.
- `skipped` holds a new thing whose id is there already (`exists`), `failed`
  one that has nowhere to go (`gone`: the list, the address, a person who
  would move, or the contact to change is no longer there).
- `undoable` is `true` for everything that is added: the person removes it in
  the app (a token can't). It is `false` for a change to a contact: what was
  there before is not kept.
- `targets` is always empty.

**`request_id`**, a UUID from the caller, makes the call happen once for that
caller. The same id again changes nothing and gives the first answer, with
`"replayed": true`, also when that answer was an error. The same id with
other arguments, or for another tool, is a 409 `conflict`. It is kept for 48
hours, with the ids and how each ended, and no name or text. The row is
written in the transaction that makes the change, so two calls at the same
moment change once and nothing is ever half done.

**`expect`** holds, for each id, the `state` the preview gave. For something
new the state says what it hangs on: the list and its name, the address a
person is put at, the people who move to a new address and where they live
now, who a reminder is for. For a contact it says how the contact is now.
Where one differs the thing is left alone and named under `skipped`:
`changed`, or `gone`.

A call with `request_id` or `expect` answers by item, with 200:

```json
{"done": ["<id>"], "failed": [{"id": "<id>", "reason": "gone"}], "skipped": [{"id": "<id>", "reason": "changed"}]}
```

`add_list_items` adds all the items it may or none: one transaction. What is
wrong with the call itself (a field that breaks a rule, a list that is
archived, an id that another household uses) is an error, and then nothing is
changed. The three work the same for someone signed in.

### Errors

Every error is `{"detail": "<plain sentence>", "code": "<what it is>"}`: the
`detail` as it always was, the `code` beside it. Over MCP the sentence is the
text of the tool error and its `structuredContent` is
`{"code": "…", "status": 404}`.

| Code | Status | |
|---|---|---|
| `forbidden_read` | 403 on a `GET`, and on `/mcp` itself | Not in a group that may read, or not for a token |
| `forbidden_change` | 403 on anything else | Not in the group that may change, or not for a token |
| `not_found` | 404 | Not there, or not the person's: the two look the same |
| `conflict` | 409 | The `request_id` stands for another call, the id is in use elsewhere, or the list is archived |
| `busy` | 429 | The database is held. Nothing was changed; the same call works a moment later |
| `upstream` | 502, 503, 504 | A server behind Nesto didn't answer. No route a token reaches asks one |
| `invalid` | 400, 422 | The request can't be taken as it is. Nothing was changed |

401 has no code: the token is no good, and why is in the log. The proxy's own
limit (20 requests a second from one address) answers 503 before Nesto is
asked, with no code. `sealed` never
comes from here. `busy` and `upstream` are not kept for a `request_id`, so the
same id can be sent again.

### Telling her

With Avizo connected, name Céleste's system under **Settings > Avizo > Also
send to these systems** (the name Avizo has for her; nothing is sent to a
system until one is named). Every notification then goes to the person and to
those systems, and says what it is beside its words:

```json
{"to": {"users": ["<sub>"], "systems": ["celeste"]},
 "system_message": {"kind": "reminder.due", "about": [{"kind": "reminder", "id": "<id>"}]}}
```

| `kind` | When | `about` |
|---|---|---|
| `reminder.due` | A reminder is due today | the `reminder` |
| `event.soon` | An event starts in about an hour | the `event` |
| `comment.mention` | Someone was mentioned in a comment | the `reminder` or `event` it is on |
| `notice.new` | A new note on the board | the `notice` |
| `nesto.test` | The test from Settings | nothing |
| `nesto.other` | Anything that names no kind | nothing |

The kinds never change their spelling, and the ids are the ones the reading
tools give. Without a system named the message is as it always was. A name
Avizo doesn't know keeps nothing from the people: it is sent again without the
systems.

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

**To 1.16 with Céleste in use:** she can't reach Nesto until access tokens are set up, and the old
way must be closed in Authentik by hand. Read the upgrade note under
[Access tokens](#access-tokens) first.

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
| POST | `/mcp` | MCP server for access tokens (see [For Céleste](#for-céleste)) |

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
