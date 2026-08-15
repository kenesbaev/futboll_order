# StadionGo

Mobile-first booking platform for football pitches in Nukus and Karakalpakstan.

## MVP

- Public field catalogue and availability without authentication.
- Customer authentication through a Telegram contact challenge.
- Google OpenID Connect for pre-authorised owners, keyed by stable Google `sub`.
- PostgreSQL-backed 10-minute slot holds and atomic multi-hour booking.
- Sandbox payment adapter plus fail-closed Payme JSON-RPC and CLICK Prepare/Complete callbacks.
- Owner dashboard, admin moderation, configurable pricing, refunds and financial ledger.
- Manual paid phone bookings for the transition period, payment reconciliation state,
  PostgreSQL notification outbox and single-use QR check-in.
- Russian (`ru`) and Karakalpak Latin (`kaa`) UI and SEO pages.

Tournaments, Google login for customers and native mobile applications are explicitly post-MVP.

## Local development

1. Copy `.env.example` to `.env`.
2. Start dependencies: `docker compose up -d postgres redis minio`.
3. Backend (PowerShell):
   - `py -3.12 -m venv .venv`
   - `.venv\Scripts\python -m pip install -e "apps/api[dev]"`
   - `.venv\Scripts\python -m alembic -c apps/api/alembic.ini upgrade head`
   - `cd apps/api; ..\..\.venv\Scripts\python -m app.seed; cd ../..`
   - `.venv\Scripts\uvicorn app.main:app --reload --app-dir apps/api`
4. Telegram during local development (a second terminal):
   - `.venv\Scripts\python -m app.telegram_polling` from `apps/api`.
   - Production uses an HTTPS webhook instead; do not run polling and a webhook together.
5. Frontend: `npm install`, then `npm run dev:web`.

Development-only login buttons are available when `APP_ENV` is not `production`. Payment confirmation is also sandbox-only unless merchant credentials are configured.

## Verification

- API: `.venv\Scripts\python -m pytest apps/api/tests`
- Web: `npm run typecheck:web; npm run lint:web; npm run build:web`

## Current integration status

- PostgreSQL/Redis and sandbox payments: implemented and locally verified.
- Telegram bot identity, outbound messaging and local polling: live-verified. The complete
  contact/login flow still requires a user canary; production delivery requires an HTTPS webhook.
- Google owner login, Payme and CLICK: implemented, but live provider canaries require real
  credentials and merchant contracts.
- S3 photo upload: validation endpoint is implemented; virus scanning and final object upload
  remain a production integration task.
- Native Android/iPhone apps and tournaments are post-launch phases and are not part of this MVP.

See [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) and
[docs/PRODUCTION_CHECKLIST.md](docs/PRODUCTION_CHECKLIST.md).
