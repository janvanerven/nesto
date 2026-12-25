# What Nesto offers Céleste

Céleste, the household's assistant, has one shape for every app: "What an app
offers Céleste" (`docs/app-contract.md` in her repository). This page says which
parts of it Nesto meets, since when, and where it does it its own way. The
README has the details under [For Céleste](../README.md#for-céleste).

Authentik decides who may open Nesto. In the app a person sees their own
household, and that is all there is: the one role (the owner) is about members,
which a token never touches. Nothing below changes that.

## The way in

| The contract | Nesto | Since |
|---|---|---|
| `/mcp`, streamable HTTP, served by the app | Yes, at `/mcp` and `/mcp/`: `backend/app/mcp_server.py`; nginx passes both on | 1.16 |
| An Authentik token for the app's own audience; signature, issuer, audience and expiry checked; the user found by `sub`; `act` kept | **Its own way.** A token for a *second* provider of Nesto's, named in Settings: see below. Checked in `auth._checked`; `act.sub` is kept and the log names it with every change a token makes | 1.16 |
| Two groups, off until the first is set | *Groups that may read* and *Groups that may also change*, under Settings > Access tokens. Saved in the database, never in the environment | 1.16 |
| Two closed lists, and a test that fails when a route is on neither | `TOKEN_READ_ROUTES` (12) and `TOKEN_WRITE_ROUTES` (10) in `backend/app/token_auth.py`; `tests/test_token_auth.py`. `/mcp` has a tool for each route on them and for nothing else; `tests/test_mcp.py` | 1.16 |
| Never on a list: what deletes, shares, makes public, or touches documents, keys, settings and members | `TOKEN_NEVER_ROUTES`, and a test that holds every route against the rule by its look | 1.16 |
| `tools/list` shows a token only what it may call | Yes: twelve reading tools, and ten more with a group that may change | 1.16 |
| A key that opens everything is not a way in | There is no key. The backup code opens set-up only, and only while no provider is in effect | - |

### Why a second provider

Nesto's app in the browser is a public OIDC client and sends its access token
with every request; there is no cookie session. A token that Céleste trades
for the same provider has the same issuer and audience. Until 1.16 that is
what she did, and Nesto took her for the person: every route was open to her,
deletes, documents, members and settings included. The lock was her own two
lists.

Nesto can't tell the two apart by anything it can rely on, so tokens for
another service come from a provider of their own (another audience, in
Authentik another issuer), and the provider people sign in with stays what it
was: a person. On top of that, a token of the sign-in provider that carries
`act`, or an `azp` other than Nesto's client, is refused everywhere.

What this leaves to the person who runs it, and Nesto can't check: removing
Céleste's provider from the federated providers of the sign-in provider in
Authentik. The README says so in its upgrade note.

## Reading

| The contract | Nesto | Since |
|---|---|---|
| Every reading tool is marked `readOnlyHint: true` and changes nothing | Marked. A token writes nothing by reading: no user is made or updated, nothing is marked read | 1.16 |
| Results are `structuredContent`, with stable ids | The same JSON as the API gives. A list comes as `{"result": [...]}`. Ids are texts (UUIDs) | 1.16 |
| Lists say when there is more | `list_reminders` and `list_notices` answer `{"result": [...], "more": bool}` and take `offset`; the API says it in `X-More`. Every other list is whole. `search` gives at most eight of each kind and doesn't say whether there were more | 1.16 |
| A `sub` sees what that person sees in the app | Yes: their household. Another household is `not_found`, never a refusal | before |

Not on the read list, though a person sees them: documents (never), expenses
and balances, loyalty cards, comments, the inbox, completion statistics,
suggestions for a list, a list's recipes, and the person's own profile.
Céleste asked for none of them. `GET /birthdays` is new for her: the same
people as the address book, by birthday.

## Changing

Ten routes: add a reminder, an event, a list, a list item, several list items,
a birthday, a person, an address; change a person, change an address.

| The contract | Nesto | Since |
|---|---|---|
| `dry_run` on every changing call: `items` with `lines`, `state`, `undoable`, `alike` | Yes: `services/previews.py`, one function for each route. `alike` is a list of ids, at most five. `undoable` is one value for the call | 1.16 |
| `request_id`: once per caller, persisted, 48 hours, `conflict` for other arguments, one transaction with the change | Yes: `services/asked.py`, table `handled_requests`, swept every 15 minutes. The caller is the person and the way in: a token and a session have ids of their own | 1.16 |
| `expect`: what changed since is left alone | Yes: `skipped` with `changed` or `gone` | 1.16 |
| By-item answers only when the new arguments are sent | Yes: `{done, failed, skipped}` with 200. Without them the route answers as before, 201 with the thing | 1.16 |
| `targets` | Always empty | - |

Where it goes its own way:

- **A new thing needs an id from the caller** once any of the three is sent.
  The id is what a card, `expect` and the answer go by. People, addresses and
  birthdays take an `id` since 1.16; the others always did.
- **A state of something new** is not about the thing (it isn't there) but
  about what it hangs on and what a card showed of that: the list and its
  name, the address and its name, the people who move and where they live.
  A reminder or event depends on nothing but who it is for.
- **Adding several items is all or none.** `expect` can leave some out; what
  is left is added in one transaction.
- **A change to a contact is not undoable**, and says so. Nesto keeps no
  earlier version.
- **A link is not for a token.** `add_list_items` over the API takes a `recipe`
  (a web address the household opens) from someone signed in; from a token
  it is refused, and the tool has no such argument.
- **The three work for someone signed in too**, as the same routes.
- **Assigning** a reminder or event to someone who is not a member is an
  error (400 `invalid`), in the dry run already.

## Errors

`code` beside `detail` on every error of the API, and in `structuredContent`
with `status` over MCP: `backend/app/errors.py`. `busy` is 429, for a held database; nginx's own rate limit answers 503
with a page of its own and no code. `upstream` exists but no token route can cause it.
`sealed` is never sent. Since 1.16.

## Telling her

| The contract | Nesto | Since |
|---|---|---|
| A stable `kind` in `system_message` | `reminder.due`, `event.soon`, `comment.mention`, `notice.new`, `nesto.test`, `nesto.other`: `avizo.KINDS` | 1.16 |
| `about: [{kind, id}]`, ids as text | `reminder`, `event`, `notice`: the ids the reading tools give | 1.16 |
| Which systems hear it is a setting, never her name in the code | Settings > Avizo > *Also send to these systems*. Empty: the message is as it was, to people only. A name Avizo doesn't know: sent again without systems | 1.16 |

A comment is not something a token can read, so `comment.mention` points at
the reminder or event the comment is on. Digests go by mail only and are not
sent to Avizo.

## The frame

As it was: Céleste's page at `/embed/nesto` in a sheet, and the messages in
`frontend/src/components/assistant/celeste-link.ts`. The `waiting` message is
not built.

## What Céleste changes to use this

**Something has to change, once**: her client ID for Nesto becomes the second
provider's. Until then Nesto refuses her (401 or 403), on purpose.

After that the API answers her as before: the eleven `GET`s and nine changes
on her lists are on Nesto's, with the same paths, bodies and answers, and an
error only gained a `code`. So her `nesto.py` keeps working unchanged.

To use the contract it shrinks to tool names, as `travel.py` did:

| She asks today | Tool |
|---|---|
| `GET /households` | `list_households` |
| `GET …/search?q=` | `search` `{household_id, q}` |
| `GET …/tasks?status=&limit=` | `list_reminders` `{household_id, status, limit, offset}` → `{result, more}` |
| `GET …/events?start=&end=` | `list_events` |
| `GET …/external-events` | `list_external_events` |
| `GET …/lists?status=` | `list_lists` |
| `GET …/lists/{id}/items` | `list_items` `{household_id, list_id}` |
| `GET …/notices?limit=` | `list_notices` → `{result, more}` |
| `GET …/meals` | `list_meals` |
| `GET …/contacts` | `list_contacts` |
| `GET …/members` | `list_members` |
| `POST …/tasks`, `/events`, `/lists`, `/birthdays`, `/contacts/people`, `/contacts/addresses` | `add_reminder`, `add_event`, `add_list`, `add_birthday`, `add_person`, `add_address` |
| `POST …/lists/{id}/items` | `add_list_item`, or `add_list_items` for a card with several |
| `PATCH …/contacts/people/{id}`, `/contacts/addresses/{id}` | `change_person`, `change_address` |

- For a card: the tool with `dry_run: true` and an `id` she makes for each new
  thing; the card is the items' `lines`. After the yes: the same arguments
  with `request_id` and `expect`, and no look before it.
- `list_reminders` and `list_notices` answer an object, not a list.
- Each tool's schema names the fields it takes; they are her field lists of
  today. `add_reminder` and `add_event` also take `recurrence_rule` and
  `recurrence_interval`, `add_list` takes `kind`.
- Her pointers for a watch: `reminder`, `event` and `notice` ids from `about`.
