# Architecture

Decks is a single Python service. The browser gets server-rendered HTML and a
few ES modules; scheduling and storage happen on the server.

## Overview

```mermaid
flowchart LR
    B[Browser<br/>HTML + ES modules] -->|HTTPS| A[FastAPI]
    A --> R[routes]
    R --> S[services]
    S --> D[(SQLite WAL)]
    R --> F[FSRS scheduler]
    A --> T[Jinja templates]
    A --> ST[static files + service worker]
```

## Request path

1. A page request hits `app/routes/pages.py` and is rendered with Jinja.
2. The browser loads `app.js`, which imports small modules from
   `app/static/modules/`.
3. Actions call JSON endpoints under `/api/` with the session cookie.
4. Routes validate input, run the query or call a service, and return JSON; the
   page updates in place.

## Layout

```text
app/
  main.py          FastAPI app, middleware, error handlers
  db.py            schema, connections, WAL
  auth.py          passwords, sessions, API tokens, rate limits
  srs.py           FSRS wrapper
  routes/          HTTP endpoints
  services/        deck, card, tag and ownership logic
  templates/       Jinja pages
  static/          CSS, ES modules, icons, service worker
tests/             pytest suite
```

## Layers

- **routes** — HTTP: parse input, check ownership, run queries, shape responses.
- **services** — shared rules: deck order, tags, duplicates, validators.
- **db** — the schema and short-lived connections, opened per operation.
- **srs** — the only place that talks to the FSRS library.

Simple queries stay next to their route, while shared rules live in services and
FSRS is isolated in `srs.py`. That keeps the app small and the tricky parts
testable without HTTP.

## Data model

| Table | Purpose |
| --- | --- |
| `users` | account, Argon2 hash, timezone, language, token version, API token hash |
| `decks` | name, position, daily new-card limit, paused flag |
| `cards` | front, back, note, tags, serialized FSRS state, due timestamp |
| `reviews` | every rating with a timestamp, used for history and undo |

SQLite runs in WAL mode with foreign keys on; deleting a user cascades to decks,
cards and reviews. `PRAGMA user_version` guards the schema version.

## Study flow

1. The client asks `/api/next/active` (all decks) or `/api/next/{deck_id}`.
2. The server picks, in order: a due review, a new card inside the daily quota,
   a learning or relearning card that is due again.
3. The client shows the front, then the back and four rating buttons.
4. `POST /api/rate/{card_id}` passes the rating to FSRS, stores the new state
   and due time, and appends a review row.
5. Undo restores the previous state sent by the client and deletes the last
   review row.

The new-card quota is counted per user's local day, using the timezone from the
account settings.

## Scheduling

FSRS, via the `fsrs` package, models memory stability and difficulty from the
rating history and returns the next due date. Ratings are 1–4: Again, Hard,
Good, Easy. The serialized card state lives in `cards.state`, so the scheduler
keeps no server-side session.

FSRS is the current generation of spaced-repetition algorithms and gives better
intervals than the older SM-2 for the same number of reviews.

## Auth and security

- Passwords: Argon2id with OWASP-minimum parameters.
- Sessions: signed cookie, 30 days, `SameSite=Lax`. A `token_version` bump
  invalidates every existing cookie on sign-out or password change.
- API: personal token (`dlk_...`), shown once, stored as a SHA-256 hash; sent as
  `Authorization: Bearer ...` or `X-API-Token`.
- Rate limits: in-memory per IP or account for login, sign-up and password
  changes. Login is limited both per IP and per email.
- Headers: CSP with a per-request nonce, `X-Frame-Options: DENY`, `nosniff`,
  and `no-store` for pages and API answers.
- Deck and card queries are scoped by `user_id`; ownership helpers return 404
  for another user's deck or card.
- Interactive API docs are disabled.

## PWA and offline

The service worker caches only `/static/*` (network-first) and serves a small
offline page for failed navigations. Pages and API answers are never cached, so
the app cannot show stale data. Offline study is deliberately not supported.

## Localization

UI strings live in `app/i18n/en.json` and `de.json` and are shared by Jinja and
the browser. The language is stored per user; without a choice the app follows
the browser. Card and deck text is never translated.

## HTTP surface

| Endpoint | Purpose |
| --- | --- |
| `POST /api/login`, `POST /api/signup`, `POST /api/logout` | accounts |
| `/api/decks...` | decks, settings, order, cards, tags |
| `POST /api/cards`, `PUT/DELETE /api/cards/{id}` | JSON card API |
| `GET /api/next/active`, `/api/next/{deck_id}` | next card to study |
| `POST /api/rate/{card_id}`, `/api/undo/{card_id}` | rating and undo |
| `POST /api/import/cards.csv`, `/api/export/cards.csv` | CSV |
| `GET /healthz` | probe that never touches the database |

## Tests

`pytest` covers auth, access rules, decks, cards, filters, the study queue,
SRS, import/export, i18n, headers, migrations and validators — 158 tests. Run
`pytest` from the project root.
