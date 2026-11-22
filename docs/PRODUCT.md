# Product

Decks is a small, self-hosted web app for learning foreign words with
flashcards and spaced repetition.

## The problem

Most flashcard apps are either heavy and full of features I never use, or too
simple to schedule reviews well. I wanted three things: add a word in a few
seconds, study comfortably from a phone, and see a card again just before I
would forget it.

## Who it is for

Me and my family. A few trusted accounts on one server. The app supports
multiple users, but it is not built to be a SaaS.

## How it is used

Decks runs in Docker on a home server and is reached from a laptop or phone over
Tailscale. The app is never exposed to the public internet, so there is no
domain or certificate management. The `data/` directory is the whole database.

## Scenarios

1. **Study** — open the app, tap Study, see a word, reveal the answer, rate it.
   The queue mixes due reviews, new cards and learning steps.
2. **Add a word** — open a deck, type the word and translation, optionally add a
   note and tags. Duplicate fronts are detected and not added twice.
3. **Import** — drop in a CSV with `deck,front,back,note,tags`; decks and cards
   appear, existing fronts are skipped.
4. **Maintain** — change the daily new-card limit, pause a deck, reorder decks,
   search cards or filter by tag.

## Design principles

- **One server, one database.** SQLite and a Docker container are enough.
- **Server-rendered first.** No frontend build step, no heavy bundle on a phone.
- **Few dependencies.** FastAPI, Jinja2, FSRS, Argon2 and a little vanilla JS.
- **Data stays with the user.** CSV export and a JSON API keep it accessible.
- **Quiet UI.** No streaks, gamification or notifications.

## Trade-offs

- SQLite on a single node is right for a family server, not for horizontal
  scaling.
- Rate limiting is in memory and resets when the process restarts.
- The schema has a version check but no migrations; an incompatible database
  must be recreated (export cards to CSV first).
- Offline mode caches static assets and shows an offline page; study itself
  needs a connection.
- Sign-up is open and there is no email verification or password recovery.
  Accounts are expected to be few and trusted.
- The interface is available in English and German only.

## Next

Schema migrations, PostgreSQL as an optional backend, a shared rate limiter, and
a small CI pipeline.
