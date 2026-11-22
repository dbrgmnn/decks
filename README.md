# Decks

Self-hosted flashcards for learning foreign words, with FSRS spaced repetition.

<p align="center">
  <a href="docs/images/home.png"><img src="docs/images/home.png" width="31%" alt="Home screen with a deck and the study queue"></a>
  <a href="docs/images/study.png"><img src="docs/images/study.png" width="31%" alt="Study session with a German card and four rating buttons"></a>
  <a href="docs/images/account.png"><img src="docs/images/account.png" width="31%" alt="Account settings with CSV import/export and an API token"></a>
</p>

*Phone screenshots: home, study session and account settings. Server-rendered and installable as a PWA.*

## Why

I wanted a flashcard app that was quick to use on a phone and scheduled reviews
properly. Nothing I tried felt right, so I built Decks for myself and my family.
It runs on a small home server and is reached from anywhere over Tailscale.

## Features

- **FSRS scheduling** — Again / Hard / Good / Easy, with undo for the last rating.
- **Decks and cards** — daily new-card limit, pause, drag to reorder, search and tags.
- **Focused study** — due reviews first, then new cards within the daily quota, then learning steps.
- **Pronunciation** — the browser reads a card aloud and detects the language from the text.
- **Your data** — CSV import/export and a personal JSON API token.
- **Installable** — works as a PWA; static assets are cached and failed navigations show an offline page. UI in English and German.

## Stack

Python 3.12 · FastAPI · Jinja2 · SQLite (WAL) · FSRS · vanilla JavaScript · Docker

## Run

```bash
./deploy.sh          # build and start
./deploy.sh pull     # pull latest code and deploy
./deploy.sh restart  # rebuild and restart
./deploy.sh logs     # follow logs
./deploy.sh down     # stop
```

Open `http://localhost:9000` (or the server's address). Runtime data lives in
`./data`; stop the container and copy that directory for a consistent backup.
Set `HTTPS_ONLY=1` in `docker-compose.yml` when the app is served over HTTPS.

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

153 tests cover auth, decks, cards, filters, the study queue, import/export,
i18n, headers and the scheduler wrapper.

## Documentation

- [Product](docs/PRODUCT.md) — the problem, the scenarios, the trade-offs.
- [Architecture](docs/ARCHITECTURE.md) — how it is built and why.

## License

MIT. See [LICENSE](LICENSE).
