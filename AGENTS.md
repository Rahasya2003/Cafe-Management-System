# AGENTS.md — Cafe Management Application (AWS Serverless)

## Stack (Fixed)
- **Frontend:** React 19 + TypeScript (strict) + Vite + Tailwind CSS v4 (hosted on **AWS Amplify**)
- **Backend:** Python 3.12 + **FastAPI** + **Mangum** (deployed on **AWS Lambda + API Gateway**)
- **Database:** **MySQL 8** + **SQLAlchemy 2.x** + **Alembic** migrations (`DECIMAL(12,2)` money, UTC timestamps)
- **Auth:** **Amazon Cognito** behind `AuthProvider` (`AUTH_MODE=mock|cognito`, local JWT + `pwdlib` Argon2 in mock/dev)
- **Image Storage:** **Amazon S3** behind `FileStorage` (`STORAGE_MODE=local|s3`)
- **Realtime:** **API Gateway WebSocket** behind `EventPublisher` (`REALTIME_MODE=polling|apigw`, with REST polling fallback)
- **Payments:** **Razorpay** behind `PaymentProvider` (`PAYMENTS_MODE=mock|sandbox|live`)
- **Exports:** `openpyxl` (6-sheet XLSX) + streaming UTF-8 CSV
- **Monitoring:** Structured JSON logs for **AWS CloudWatch**
- **Testing:** **Pytest** (backend) + **Playwright** (E2E) + Vitest (frontend modules)

## Roles (Strict — NO Waiter Role)
- `OWNER` — Full access, settings, staff, tables/QR, billing/reopen/refund, **Owner Analytics**, **Data Export / Master Data**, audit history.
- `MANAGER` — Live orders, menu/prices/images/availability, order amendments (extra items), payment status/confirmation, manual table occupy/clear. **No** owner analytics, unrestricted exports, or security/staff administration.
- `KITCHEN` — Focused chronological KDS only (Order # primary, Table secondary), item-level status updates.
- `GUEST` — Public `/menu/{secure-table-token}` only. No account, no login, no cross-table access.

## Locked Product Decisions
1. **UPI/QR:** Razorpay gateway with raw-body HMAC webhook confirmation + `mock` mode. Cash stays `UNPAID` until staff confirm receipt. Selecting/scanning UPI never marks a bill paid.
2. **Order numbering:** Reset **per cafe business day** (`#001`, `#002`, ...) with configurable `business_day_cutoff_hour` for midnight-crossing hours. Atomic via `sequence_counters` (`SELECT ... FOR UPDATE`) + unique `(business_date, order_number)`.
3. **Manager-added items:** Keep original order number + linked `order_amendments` extra kitchen ticket (`#001 · Add-on #1`) with its own timestamp for chronological kitchen sorting.
4. **Table occupancy:** **Staff must explicitly mark tables occupied and cleared.** If an order arrives before a table is marked occupied, mark occupancy unstarted and label utilisation as an *estimate*—never fabricate timestamps.
5. **Taxes & service charge:** **Tax-inclusive** menu prices (GST included inside item price), configurable service charge (default `0%`), CGST/SGST split using `DECIMAL(12,2)` arithmetic (`cgst = floor_2(tax/2)`, `sgst = tax - cgst`).

## Modular Architecture Rule
Never couple one feature panel directly to another panel's internal state or tables.
- Frontend: `frontend/src/app` (thin routing), `frontend/src/shared` (design tokens, UI primitives, API types), `frontend/src/modules/<feature>` (components, hooks, API client, types, validation, tests).
- Backend: `backend/app/core` (config, security, permissions, storage, realtime, logging), `backend/app/db` (models, session, migrations), `backend/app/api/v1` (thin routers), `backend/app/modules/<domain>` (business rules & services).
- Prefer additive, backward-compatible Alembic migrations. Never drop/recreate production tables.

## Commands
- `docker compose up -d` — Start local MySQL 8
- `cd backend && alembic upgrade head` — Run DB migrations
- `cd backend && python seed.py` — Seed dev data (refuses `ENVIRONMENT=production`)
- `cd backend && uvicorn app.main:app --reload --port 8000` — Local FastAPI server
- `cd backend && pytest` — Backend tests
- `cd frontend && npm run dev` — Local Vite dev server
- `cd frontend && npm run typecheck && npm run build` — Typecheck & build for Amplify
