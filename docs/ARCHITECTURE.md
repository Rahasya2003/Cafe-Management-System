# System Architecture

## High-Level AWS Serverless Topology

```mermaid
flowchart LR
  Guest["Customer Phone (/menu/:token)"] --> Amplify["AWS Amplify (React + Vite + TS)"]
  Staff["Owner / Manager / Kitchen"] --> Amplify
  Amplify -->|"HTTPS REST /api/v1/*"| APIGW["API Gateway HTTP API"]
  APIGW --> Lambda["AWS Lambda (FastAPI + Mangum)"]
  Lambda --> RDS["MySQL 8 (RDS / Docker)"]
  Lambda --> S3["Amazon S3 (Menu Images)"]
  Lambda --> Cognito["Amazon Cognito (Staff JWT)"]
  Lambda --> Razorpay["Razorpay API"]
  Razorpay -->|"Raw HMAC Webhook"| APIGW
  Lambda --> CW["AWS CloudWatch JSON Logs"]
```

## Strict Modular Boundaries
- **Frontend (`frontend/src/`):**
  - `app/` — thin routing & lazy-loaded Owner chunks (keeps mobile customer menu fast)
  - `shared/` — design tokens, API client, shared DTO types
  - `modules/` — `auth`, `customer-menu`, `cart-checkout`, `tables-qr`, `menu-management`, `order-management`, `kitchen-display`, `owner-analytics`, `data-exports`
- **Backend (`backend/app/`):**
  - `core/` — config, CloudWatch JSON logging, `Decimal` GST math, Argon2/JWT/Cognito security, RBAC dependencies, `FileStorage` (`local`/`s3`), `EventPublisher` (`polling`/`apigw`)
  - `db/` — SQLAlchemy 2.1 models (`DECIMAL(12,2)`, UTC timestamps, MySQL 8 generated-column unique constraint `uq_one_open_session_per_table`), Alembic migrations
  - `modules/` — `staff`, `settings`, `tables_qr`, `menu`, `orders` (incl. `amendments`), `kitchen`, `billing_payments`, `analytics`, `exports`, `audit`

## Order & Amendment Flow
1. Guest opens permanent `/menu/{secure-table-token}` (no login). Server resolves SHA-256 hash to one active table.
2. Order submission revalidates availability, modifiers & prices server-side, allocates `#001, #002, ...` atomically per `business_date` via `sequence_counters` (`SELECT ... FOR UPDATE`), stores immutable item snapshots, and creates a `PRIMARY` bill with `payment_status = UNPAID`.
3. Kitchen updates individual items (`NEW → IN_PROGRESS → READY → DELIVERED | CANCELLED`); `order.derived_status` updates automatically (`PARTIALLY_DELIVERED` when some items are delivered and others remain pending).
4. Manager manual item additions keep the original `#00X`, create a linked `order_amendments` extra kitchen ticket (`#00X · Add-on #1`) sorted chronologically by its own timestamp, and recalculate bills (creating an `ADDITIONAL_CHARGE` bill instead of mutating a `PAID` bill).
5. Payments verify raw-body HMAC signatures on `/api/v1/webhooks/razorpay` and deduplicate via `webhook_events`.
6. Owner Analytics & 6-sheet XLSX / UTF-8 CSV exports are strictly gated by `require_owner` on the backend.
