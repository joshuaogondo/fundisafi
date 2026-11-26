# FUNDISAFI

FUNDISAFI connects Kenyan customers with trusted local skilled workers
(fundis/Jua Kali) and helps fundis reach more customers through a simple,
mobile-first marketplace.

## The problem

Many skilled workers in Kenya's informal sector depend on word of mouth and
have limited ways to demonstrate their experience or find steady work.
Customers, meanwhile, can struggle to discover reliable tradespeople, compare
their services, and feel confident about payment. FUNDISAFI brings discovery,
verification, job requests, reviews, and payment status into one service,
including SMS and USSD options for low-data access.

## Features

- **Phone and OTP authentication** for customer and fundi accounts.
- **Fundi discovery** by trade and location, with profiles, ratings, and
  verification indicators.
- **Identity and skill verification workflow** for fundi profiles.
- **Job requests and status tracking** between customers and fundis.
- **M-Pesa Daraja STK Push** with callback-driven escrow status and
  customer-approved release tracking.
- **Ratings and reviews** for completed jobs.
- **Africa's Talking SMS and USSD** for job alerts, fundi search, job actions,
  and availability management.
- **Browser frontend** served by FastAPI at `/`.

> The current payment release endpoint records release approval/status; configure
> and verify any real-world payout/disbursement process separately before
> production use.

## Technology and architecture

- **API:** FastAPI and Uvicorn, with interactive OpenAPI documentation.
- **Configuration and validation:** Pydantic v2 and `pydantic-settings`.
- **Persistence:** PostgreSQL with SQLAlchemy 2.x async sessions and `asyncpg`.
- **Integrations:** Safaricom M-Pesa Daraja and Africa's Talking SMS/USSD.
- **Frontend:** Static HTML, Tailwind CSS CDN, and vanilla JavaScript.

The `app/api/` package contains route handlers; `app/models/` defines database
entities; `app/schemas/` defines request/response validation; `app/core/`
contains integration and security helpers. `app/database.py` creates the async
SQLAlchemy engine and sessions. `frontend/` contains the browser application.
The current additive database setup/migration command is `app.migrate`.

## Local development

### Prerequisites

- Python 3.11
- PostgreSQL running locally, with a database and credentials available

From the project root, create and activate a virtual environment.

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

**macOS/Linux**

```sh
python3.11 -m venv .venv
source .venv/bin/activate
cp .env.example .env
```

Create a PostgreSQL database named `fundisafi` (for example, with pgAdmin or
`createdb fundisafi`) and set the matching username/password in `DATABASE_URL`.
The migration creates tables, but it does not create the PostgreSQL database
itself.

Install dependencies:

```sh
python -m pip install -r requirements.txt
```

Edit `.env` and set `DATABASE_URL` to your PostgreSQL database. The example uses
`APP_ENV=development`, `DEBUG=true`, and `MPESA_ENV=mock`. In this mode, SMS
messages are logged when Africa's Talking credentials are blank, and M-Pesa
payments can be simulated. Do not use the development secrets or mock modes in
a production deployment.

Create/update tables and load sample skills, customers, and fundis:

```sh
python -m app.migrate
python -m app.seed
```

The seed script is development-only and idempotent. It creates sample accounts
for `+254700000001`, `+254700000002`, `+254711111111`, and `+254722222222`.
Request an OTP for a sample phone through the API; with `DEBUG=true`, the
development response includes the OTP.

Start the application:

```sh
uvicorn app.main:app --reload
```

Open the frontend at <http://127.0.0.1:8000>, the health check at
<http://127.0.0.1:8000/health>, and the interactive API docs at
<http://127.0.0.1:8000/docs>. The OpenAPI schema is at
<http://127.0.0.1:8000/openapi.json>.

## Environment variables

See `.env.example` for the full list and defaults. In brief:

- `DATABASE_URL` points to PostgreSQL.
- `SECRET_KEY` signs authentication tokens; use a unique secret of at least
  32 characters outside development. `JWT_SECRET_KEY` is accepted as a legacy
  alias.
- `MPESA_ENV` is `mock`, `sandbox`, or `production`. Sandbox/production require
  Daraja credentials, callback URL, and a callback token; production callback
  URLs must use HTTPS.
- `AT_USERNAME` and `AT_API_KEY` enable SMS delivery. In production, set
  `AT_ENVIRONMENT=production` for live Africa's Talking.
- `AT_USSD_CALLBACK_TOKEN` is required outside development. Configure the
  provider's callback URL with `?token=<value>`.
- `APP_NAME`, `APP_ENV`, `DEBUG`, `ADMIN_API_KEY`, `JWT_ALGORITHM`, OTP/token
  expiry settings, `MPESA_TRANSACTION_TYPE`, and `MPESA_TIMEOUT_SECONDS` are
  also configurable; see the example file for their values.

Never commit `.env` or deployment secrets. Keep `.env.example` populated only
with safe defaults and blank secret values.

## Deployment

The repository includes a Python 3.11 slim [Dockerfile](./Dockerfile), a
[Procfile](./Procfile), and a [Render Blueprint](./render.yaml). The Dockerfile
serves `uvicorn app.main:app` on `0.0.0.0:$PORT` (defaulting to port 8000).
The Blueprint provisions a private PostgreSQL database in Frankfurt, connects
it to the web service, runs `python -m app.migrate` before deployment, and
checks `/health`. The Blueprint leaves plan selection to Render defaults;
review current pricing before provisioning, as deployment may incur charges.

To deploy on Render:

1. Push the repository to GitHub and create a new Blueprint from that
   repository in Render.
2. Provide the M-Pesa Daraja **sandbox** consumer key, consumer secret,
   shortcode, and passkey when prompted. The Blueprint generates `SECRET_KEY`,
   `AT_USSD_CALLBACK_TOKEN`, and `MPESA_CALLBACK_TOKEN`; keep these values
   private and persistent.
3. Confirm `MPESA_CALLBACK_URL` matches the deployed service's public HTTPS
   URL plus `/payments/callback` before testing. The integration appends
   `MPESA_CALLBACK_TOKEN` as the callback's `token` query parameter.
4. Add `AT_USERNAME` and `AT_API_KEY` in the Render dashboard when enabling
   Africa's Talking SMS/USSD. Set `AT_ENVIRONMENT=production` when using live
   Africa's Talking credentials.
5. After sandbox testing, set `MPESA_ENV=production` and replace the Daraja
   values with production credentials before processing live payments.

The Blueprint uses `APP_ENV=production` and `DEBUG=false`; `MPESA_ENV=mock` is
not allowed there. Therefore, valid Daraja sandbox or production credentials
must be supplied for the service to start. For other platforms, configure the
same production variables and a reachable PostgreSQL `DATABASE_URL`, and run
`python -m app.migrate` as a pre-deploy/release step. The settings convert
Render's `postgres://`/`postgresql://` connection URL to the SQLAlchemy
`asyncpg` driver format used by the app.

For M-Pesa and USSD callbacks, configure the generated callback tokens with the
respective providers and verify sandbox flows before enabling live traffic.
