# Refactor Guide: Layered Structure

Status: **structure migrated** on branch `refactor`; remaining work is listed in section 8. This guide tells contributors where
code goes and how to merge work without conflicts while the move happens.

## 1. Target layout

```
src/
├── repositories/      Data access. The only place that imports sqlite3.
│   ├── db.py              connection, migrations, schema.sql, migrations/
│   ├── users.py           users, Warwick reference people/students, registrations,
│   │                      login attempts, auth audit
│   ├── departments.py     departments and courses
│   ├── bookings.py        bookings, resources, closures, conflicts, booking audit,
│   │                      analytics rows
│   └── seed.py            synthetic seed data
├── models/            Shared entities and errors (see section 7).
├── features/          Business logic, split by business requirement.
│   ├── auth/              login, registration, role permission matrix
│   ├── bookings/          create / edit / move / cancel, conflict + capacity rules
│   ├── suggestions/       finding and ranking suggested resources and slots
│   ├── analytics/         usage analytics and reports (not in the original sketch)
│   └── retention/         12-month retention review: notices, replies, delete or mask
├── endpoints/
│   └── endpoints.py       ONE file: every public function the frontend may call,
│                          plus the request/response data models
└── frontend/          Streamlit only: app.py, pages/, ui.py, viewmodels/, charts
```

## 2. Dependency rule

```
frontend  ->  endpoints  ->  features  ->  repositories
```

Imports point one way only, from the top of this chain to the bottom, and a layer
may import only the layer directly below it. No skipping.

- `frontend` imports only `endpoints` (plus the shared kernel below).
- `endpoints` imports only `features`.
- `features` import only `repositories`.
- `repositories` import nothing from the chain.
- **Shared kernel:** `models/` and `config.py` are not layers. Any layer may import
  them, but they import nothing from the chain. `frontend` may use them only for
  types it receives from `endpoints`; it never reaches past `endpoints` for logic.
- **Features among themselves:** a feature may import another feature's public class
  only in this order, so there are no cycles: `auth` <- `bookings` <-
  `suggestions`, `analytics`. `setup` and `retention` import no other feature.
- Only `repositories` imports `sqlite3`. Only `frontend` imports `streamlit`.
- Construction follows the same chain: `Endpoints(db_path)` builds the feature
  services, and each service builds its own repositories from the `Database` class.
  `frontend` never creates a connection or a repository.
- `tests/test_layer_boundaries.py` enforces all of this by parsing imports.

## 2a. Tests mirror the source tree

`tests/` copies the structure of `src/`: `src/features/bookings/booking_service.py`
is tested by `tests/features/bookings/test_booking_service.py`, and so on for
`repositories/`, `endpoints/`, `frontend/` and `models/`. Each test file covers one
class. Cross-layer tests (layer boundaries, end-to-end flows) live in
`tests/test_layer_boundaries.py` and `tests/integration/`. Shared fixtures stay in
`tests/conftest.py`.

## 3. Where does my change go?

| I am changing...                                 | It goes in                              |
| ------------------------------------------------ | --------------------------------------- |
| SQL, schema, migrations, seed data               | `repositories/`                         |
| A booking/auth/suggestion rule or permission     | `features/<feature>/`                   |
| A new thing the UI can ask for                   | a function in `endpoints/endpoints.py`  |
| A request/response shape                         | `endpoints/endpoints.py`                |
| Streamlit widgets, layout, charts, view state    | `frontend/`                             |
| A new business requirement                       | a new folder under `features/`          |

## 4. Old location -> new location

| Old (`src/booking_app/`)                          | New (`src/`)                                      |
| ------------------------------------------------- | ------------------------------------------------- |
| `db.py`, `schema.sql`, `migrations/`              | `repositories/db.py`, `repositories/schema.sql`, `repositories/migrations/` |
| `repositories.py` (user/registration/login funcs) | `repositories/users.py`                           |
| `repositories.py` (departments, courses)          | `repositories/departments.py`                     |
| `repositories.py` (bookings, resources, audit, analytics rows) | `repositories/bookings.py`           |
| `seed.py`                                         | `repositories/seed.py`                            |
| `auth.py`, `services/registration_service.py`     | `features/auth/`                                  |
| `services/booking_service.py`, `validation.py`, `services/reference_service.py` | `features/bookings/` |
| `services/search_service.py`                      | `features/suggestions/`                           |
| `analytics.py`, `services/analytics_service.py`, `benchmark.py` | `features/analytics/`               |
| `models.py`                                       | `endpoints/endpoints.py` (see section 6)          |
| `app.py` (seeding/migration calls move to `features/setup/`), `pages/`, `ui.py`, `viewmodels/`, `visualization.py` | `frontend/`          |
| `config.py`                                       | `src/config.py` (shared by all layers)            |

Use `git mv` so history follows the files.

## 5. How to merge during the refactor

1. Branch from `refactor`, not `main`, for anything that touches moved files.
   Name branches `refactor/<topic>`.
2. The refactor lands as small, ordered PRs (one layer each, in the order
   repositories -> features -> endpoints -> frontend). Each PR must leave the app
   running and `pytest` green. Do not mix moves with behaviour changes.
3. If you have an open branch off `main` that edits an old file:
   - Merge or rebase `refactor` into it after the relevant PR lands.
   - Git follows `git mv` renames, so conflicts are usually resolved by keeping
     your edit in the new file. If git cannot detect the rename (a file was split,
     like `repositories.py`), copy your changed function into the new module from
     section 4 by hand.
4. Do not add new files to the old `src/booking_app/` locations once the matching
   layer PR has merged.
5. When `refactor` is complete it merges to `main` with a merge commit, so the
   renames stay visible in history.

## 6. Decisions made

- Shared entities live in `src/models/`. `endpoints/endpoints.py`
  holds only request/response shapes. `models` may be imported by every layer and
  imports nothing from them.
- Generic top-level package names (`repositories`, `features`, `endpoints`,
  `frontend`, `models`) are kept on purpose.
- `analytics` is a fourth feature alongside `auth`, `bookings` and `suggestions`.
- `retention` is a further feature. It imports no other feature, and is not run at app start-up
  because it deletes data (see `07_retention_testing_guide.md`).
- `setup` is a fifth, small feature that exists only to keep the layering strict.

## 7. Class conventions

**File rules**

1. A class with **two or more methods** that is used outside its own file gets its
   **own file**, named after it in snake_case (`BookingService` ->
   `booking_service.py`).
2. A class used **only inside one file** stays in that file with the class that uses
   it. It does not get its own file, however many methods it has.
3. Classes with **one method or none** (dataclasses, exceptions) may be grouped by
   theme in one file, e.g. `models/booking.py` holds `Booking`, `BookingInput`,
   `BookingUpdate`, `BookingFilters`, and `models/errors.py` holds the exceptions.
   The request/response dataclasses therefore sit inside `endpoints/endpoints.py`
   with `Endpoints`.

**Class rules**

- **Repositories:** constructed with a connection. Methods are the old
  `fetch_*`/`insert_*` functions and return model objects, never rows.
- **Services:** hold the rules and build their own repositories from `Database`.
- **Policies and validators:** plain classes with no I/O, so they test without a
  database.
- **Models:** frozen dataclasses. Errors extend `Exception`.
- **Frontend pages:** each page is a class with a `render()` method. State lives in
  `st.session_state`, not on instance attributes, because Streamlit re-runs the
  script on every interaction.
- Prefer composition. Avoid inheritance except for exceptions and a shared `Page`
  base class.

## 8. Status and remaining work

Done: `models/`, `repositories/`, `features/`, `endpoints/` and `frontend/` exist,
`src/booking_app/` is gone, and `tests/` mirrors `src/`. The layer rules in section 2
are enforced by `tests/test_layer_boundaries.py`.

Still to do:

- Several test files cover more than one class (for example
  `tests/features/bookings/test_booking_conflicts.py` and
  `tests/features/analytics/test_analytics_metrics.py`). Split them so each test file
  matches one class.
- Most classes are collections of `@staticmethod`s carried over from the old
  modules (`Seeder`, `Ui`, `ChartRenderer`, the page classes, the analytics
  metrics). Move shared state into constructors as each is next touched.
- `Endpoints` and the frontend still import `models` directly for types. Section 2
  allows this as part of the shared kernel.
