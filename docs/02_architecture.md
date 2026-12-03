# Prototype Architecture (Current)

This document describes the current code structure and runtime flow used by the
stable Streamlit prototype.

## Layer model

```text
frontend (Streamlit pages)
  -> frontend/viewmodels
  -> endpoints/Endpoints façade
  -> features/* services
  -> repositories/*
  -> SQLite (data/bookings.db)

models/ and config.py are shared across layers.
```

Dependencies are one-way and should not skip layers.

## 1) Frontend layer (`src/frontend/`)

**Owns**

- Streamlit app startup and route wiring (`frontend/app.py`).
- Session state, sidebar navigation, and page composition.
- Collecting user input and rendering outputs/errors.

**Must not**

- Execute SQL.
- Re-implement domain permissions/validation.

Key modules:

- `frontend/app.py` (`App.run`) bootstraps the application.
- `frontend/pages/` contains page classes for auth, bookings, sessions,
  analytics, reports, retention, and special-resource access.

## 2) ViewModel layer (`src/frontend/viewmodels/`)

**Owns**

- Page-level orchestration logic that prepares data for the UI.
- Role/capability-aware view state composition.

**Must not**

- Import or depend on SQL/repository internals.
- Duplicate business validation that belongs in services.

Current view-model modules:

- `auth_view_model.py`
- `booking_view_model.py`
- `analytics_view_model.py`
- `resource_access_view_model.py`

## 3) Endpoint façade (`src/endpoints/endpoints.py`)

`Endpoints` is the single app-facing API for frontend/viewmodels.

**Owns**

- Composing service objects against one connection per unit of work.
- Stable method surface for auth, booking CRUD, search, availability,
  analytics, reports, retention, and access-request workflows.

**Must not**

- Talk to SQLite directly.
- Contain business rules that already exist in `features`.

Representative endpoint operations:

- `sign_in`, `register_account`, `demo_accounts`
- `create_booking`, `update_booking`, `cancel_booking`, `delete_booking`
- `search_bookings`, `busy_intervals`, `session_slots`
- `build_report`, `export_tables` (via analytics service)
- `request_special_resource_access`, `review_special_resource_access_request`
- `run_retention_review`, `submit_retention_choice`

## 4) Feature/service layer (`src/features/`)

Feature packages:

- `auth`: authentication, lockout handling, registration and role policy.
- `bookings`: validation, conflict checks, booking lifecycle rules.
- `suggestions`: search and availability computations.
- `analytics`: report build, metric tables, privacy suppression helpers.
- `resource_access`: special-resource access request workflow.
- `retention`: retention notices and settlement processing.
- `setup`: startup seed/migrate/directory-load/session-slot top-up.

**Owns**

- Business rules and permission checks.
- Use-case orchestration across repositories.

**Must not**

- Render UI concerns.
- Bypass repository abstractions.

## 5) Repository/data layer (`src/repositories/`)

**Owns**

- Connection setup and FK enforcement (`Database.connect`).
- Schema initialization, migrations, and transaction guardrails.
- SQL persistence for users, resources, bookings, analytics rows,
  retention notices, and access requests.
- Synthetic seeding and directory-load helpers (`seeder.py`).

**Must not**

- Implement UI behavior.
- Decide role-based access policy owned by services.

## Startup lifecycle

At app startup (`frontend/app.py`):

1. `App.ensure_database(...)` calls `Endpoints.ensure_database(...)`.
2. `SetupService.ensure_database(...)`:
   - seeds first-run data when database file is absent,
   - migrates until current schema (`PRAGMA user_version = 9`),
   - loads/refreshes Warwick directory rows when required,
   - tops up upcoming session slots.
3. App creates `Endpoints` and routes page actions through that façade.

## Component diagram

```mermaid
flowchart TB
    U[Authenticated user] --> V[Frontend pages\nStreamlit]
    V --> VM[ViewModels]
    VM --> E[Endpoints façade]
    E --> F[Feature services]
    F --> R[Repositories]
    R --> DB[(SQLite)]
    F --> M[Domain models]
    E --> M
    V --> M
```

## Package tree (current)

```text
src/
├── config.py
├── models/
├── repositories/
│   ├── database.py
│   ├── schema.sql
│   ├── migrations/
│   └── *_repository.py
├── features/
│   ├── analytics/
│   ├── auth/
│   ├── bookings/
│   ├── resource_access/
│   ├── retention/
│   ├── setup/
│   └── suggestions/
├── endpoints/
│   └── endpoints.py
└── frontend/
    ├── app.py
    ├── pages/
    └── viewmodels/
```

## Design notes

- Keep validation/permission logic in services, and keep constraints/triggers in
  the database as integrity backstops.
- New features should be added in `features/*` and exposed via `Endpoints`
  rather than calling repositories from UI code.
- Database-level design details are documented in
  [03_database_design.md](./03_database_design.md).
