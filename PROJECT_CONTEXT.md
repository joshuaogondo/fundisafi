# FUNDISAFI - Project Context

## What is FUNDISAFI?
FUNDISAFI is a Kenyan platform that connects customers with verified skilled informal workers (Fundis / Jua Kali) such as plumbers, electricians, carpenters, masons, cleaners, painters, mechanics, etc.

Core Value Proposition:
- Customers can easily find trusted, rated, and available Fundis near them.
- Fundis get more consistent work with fair payments (M-Pesa).
- Strong focus on Trust, Verification, Ratings, and Location.

## Target Users
1. Customers (homeowners, small businesses, landlords)
2. Fundis (skilled informal workers)

## Tech Stack (MVP)
- Backend: FastAPI (Python)
- Database: PostgreSQL + SQLAlchemy + Alembic
- Authentication: Phone number + OTP
- Payments: M-Pesa Daraja API with escrow
- Messaging: Africa's Talking SMS and USSD
- Location: County + Sub-county + optional GPS

## Core Features for MVP (Priority Order)
1. User registration & login (Customer + Fundi) using phone number
2. Fundi Profile (skills, experience, location, rates, portfolio)
3. Customer can search Fundis by skill + location
4. Request a Fundi / Create a job request
5. Ratings & Reviews system
6. Basic verification status for Fundis
7. M-Pesa escrow payments
8. Low-data SMS and USSD access

## SMS & USSD
- SMS delivery uses Africa's Talking, with a logged mock when credentials are
  absent in development.
- USSD callbacks use `POST /ussd/callback` and standard Africa's Talking form
  fields. In non-development environments, protect the callback with
  `AT_USSD_CALLBACK_TOKEN` and include it as a `token` query parameter in the
  provider callback URL.
- Fundi availability is stored on `FundiProfile`; apply the additive update in
  `app/migrate.py` when upgrading an existing database.

## Coding Rules
- Use clean, modern FastAPI structure
- Use Pydantic v2 schemas
- Use SQLAlchemy 2.0 style
- Separate models, schemas, api routes, and services
- Always include type hints
- Write production-ready, readable code
- Prefer async where possible