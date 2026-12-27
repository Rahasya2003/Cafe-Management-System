# Cafe Management Application (AWS Serverless)

A modular, single-cafe QR ordering and operations web application built for **10 tables (`T-01`–`T-10`)**:
- **Frontend:** React 19 + TypeScript + Vite + Tailwind CSS v4 (hosted on **AWS Amplify**)
- **Backend:** Python 3.12 + **FastAPI** + **Mangum** (deployed on **AWS Lambda + API Gateway**)
- **Database:** **MySQL 8.0** + **SQLAlchemy 2.1** + **Alembic** (`DECIMAL(12,2)` money, UTC timestamps)
- **Auth:** **Amazon Cognito** (`AUTH_MODE=cognito`) or local JWT + Argon2 (`AUTH_MODE=mock`)
- **Storage:** **Amazon S3** (`STORAGE_MODE=s3`) or local disk (`STORAGE_MODE=local`)
- **Payments:** **Razorpay** (`PAYMENTS_MODE=sandbox|live`) with raw-body HMAC webhook verification + `mock` mode
- **Exports:** `openpyxl` **6-sheet XLSX** + **streaming UTF-8 CSV**
- **Monitoring:** Structured JSON logs for **AWS CloudWatch**

> **Roles (strict — no waiter role):** `OWNER`, `MANAGER`, `KITCHEN`, and public `GUEST` (`/menu/{secure-table-token}`, zero login).

---

## Quick Start (Local Development)

### Prerequisites
- Python 3.12
- Node.js 22+ LTS (`npm`)
- Docker Desktop (running)
- Git

### 1. Environment Variables
```powershell
Copy-Item .env.example .env
# In frontend/.env.local:
# VITE_API_BASE_URL=http://localhost:8000/api/v1
```
*(Local dev defaults to `mock` / `local` / `polling` modes — no paid API keys required to start.)*

### 2. Start MySQL 8.0
```powershell
docker compose up -d --wait
```

### 3. Backend Setup, Migrations, Seed & Run
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe seed.py   # dev-only; prints 10 unique /menu/{token} QR URLs
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> **Windows note:** If Application Control blocks `pip.exe` or `pytest.exe`, run them via `.\.venv\Scripts\python.exe -m pip ...` and `.\.venv\Scripts\python.exe -m pytest ...`.

### 4. Frontend Setup & Run
```powershell
cd frontend
npm install
npm run typecheck
npm run dev
```
Open `http://localhost:5173`.

### Development Seed Logins (NEVER used in production)
- **Owner:** `owner@cafe.local` / `Owner@12345`
- **Manager:** `manager@cafe.local` / `Manager@12345`
- **Kitchen:** PIN `2468` (or `kitchen@cafe.local` / `Kitchen@12345`)

---

## Testing
```powershell
# Unit tests (no DB required)
cd backend
.\.venv\Scripts\python.exe -m pytest tests -v

# Live MySQL 8 integration smoke tests (requires cafe_mysql running)
.\.venv\Scripts\python.exe -m tests.integration_smoke
.\.venv\Scripts\python.exe -m tests.integration_p5_p6
.\.venv\Scripts\python.exe -m tests.integration_p7_p8

# Frontend typecheck & production build
cd ..\frontend
npm run typecheck
npm run build
```

---

## Razorpay Test Mode & Webhooks
1. Sign in to [Razorpay Dashboard](https://dashboard.razorpay.com/app/keys) → switch to **Test Mode** → generate API keys.
2. Put in `.env` (or AWS Secrets Manager / Parameter Store in prod):
   ```env
   PAYMENTS_MODE=sandbox
   RAZORPAY_KEY_ID=rzp_test_...
   RAZORPAY_KEY_SECRET=...
   RAZORPAY_WEBHOOK_SECRET=...
   ```
3. Under **Settings → Webhooks**, register:
   `https://<your-api-gateway-url>/api/v1/webhooks/razorpay`
   Events: `payment.captured`, `payment.failed`.
4. **Truthful payment invariant:** Selecting UPI/QR or Cash never marks a bill `PAID`. Cash stays `UNPAID` until staff confirm receipt; UPI is confirmed only via verified raw-body HMAC webhook or manual UTR verification.

---

## AWS Production Deployment
1. **Database:** Provision **Amazon RDS for MySQL 8.0** (enable automated daily backups + Multi-AZ if needed). Run `alembic upgrade head` against RDS.
2. **Backend (Lambda + API Gateway + Cognito + S3):**
   ```powershell
   sam build -t infra/template.yaml
   sam deploy --guided
   ```
   Pass strong random `QrEncryptionSecret` and `JWT_SECRET` values, your Amplify `FrontendBaseUrl`, and Razorpay secrets via SSM Parameter Store / Secrets Manager.
3. **Frontend (AWS Amplify):**
   Connect your GitHub repository in AWS Amplify Console (uses [infra/amplify.yml](infra/amplify.yml)), set `VITE_API_BASE_URL` to the `HttpApiUrl` output from SAM, and deploy.
4. **Realtime updates:** Uses resilient REST polling (`REALTIME_MODE=polling`) by default for Lambda compatibility. Switch to `REALTIME_MODE=apigw` and set `APIGW_WS_ENDPOINT_URL` once API Gateway WebSocket routes are deployed.

---

## Backup & Restore (MySQL 8)
```powershell
# Backup (local Docker)
docker exec cafe_mysql mysqldump -u cafe_user -pcafe_dev_password cafe_db > backup_cafe.sql

# Restore (local Docker)
Get-Content backup_cafe.sql | docker exec -i cafe_mysql mysql -u cafe_user -pcafe_dev_password cafe_db
```
In production, use **Amazon RDS automated snapshots** + point-in-time recovery, and test restores periodically in a staging instance.

---

## Key Documentation
- [AGENTS.md](AGENTS.md) — Stack, commands, roles & invariants
- [docs/DECISIONS.md](docs/DECISIONS.md) — Locked architectural & business decisions
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System diagram, module boundaries & workflows
