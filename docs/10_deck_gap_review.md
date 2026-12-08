# Deck Gap Review and Architecture Questions

- **Deck:** *Learning-Resource Booking Prototype (Extended Security & Privacy Edition).pptx*, 24 slides
- **Code:** `main` @ `f36c37b`. 513 tests pass in about 10 s.
- **Viewpoint:** a senior software architect on the panel. What will they ask, what does the code
  actually do, and what is missing from the slides?

---

## 0. Fix today: an OAuth client secret is committed

`.streamlit/secrets.toml.example` is **tracked in git** and contains a real-format Google OAuth
**client ID and client secret** (`GOCSPX-…`).
- **Added in:** commit `0d0fa3a` (1 Dec).
- **Pushed to:** `origin/main` and `origin/migration_fix_ansh`.
- **Exposure:** the GitHub repo is private (the public API returns 404). Anyone with repo access can
  read the secret, which includes markers if you submit the repo.

**Do this:**
1. In Google Cloud Console → *APIs & Services → Credentials*, **reset the client secret** so the old
   one stops working. Keep the consent screen in *Testing* with named test users.
2. Put `replace-me` back in both fields of the example file.
3. Share real values only through a password manager.
4. Add secret scanning: a `gitleaks` pre-commit hook, or GitHub secret scanning with push protection.
   Once the secret is rotated, rewriting history is optional.

Everything else is handled correctly. `.env`, `.env.*`, `*.bak` and `.streamlit/secrets.toml` are
gitignored, and none of them has ever been committed.

---

## 1. Slides that no longer match the code

| Slide | Deck says | Code actually does |
|---|---|---|
| 19 | 441 tests, 44 test files | **513 tests in 43 files**, all passing |
| 10 | 19 tables, 12 views, 38 triggers | **22 tables, 6 views, 38 triggers** (schema v9). The table list leaves out `auth_identities`, `auth_challenges` and `auth_events`. `warwick_student` should be `warwick_students`. |
| 12 vs 17 | Slide 12: "8 aggregate CSVs"; slide 17: "10" | **10.** No-show rates and special-access demand were added. |
| 8, 9 | External MVVM image from a blog; a "three-layer" map listing `app.py`, `pages/`, `services/`, `analytics.py`, `repositories.py`, `db.py` | Those paths no longer exist. The actual structure is `frontend/` (pages + viewmodels) → `endpoints/` (facade) → `features/` (auth, bookings, analytics, retention, resource_access, suggestions, setup) → `repositories/` → SQLite, with `models/` shared. Draw your own diagram. |
| 11 | "Login Simulation", `STU\d{6}` ID check | There are **three sign-in paths:** Google/Microsoft (OIDC via `st.login`); a 7-digit ID + password (scrypt) followed by an emailed 6-digit code or one-time link; and **mock login** (demo accounts, or any ID with no password), which is **on by default**. Self-registration also exists. |
| 6 | "Two-factor: email confirmation link used for now" | A code **or** a link. Each expires in 10 min, dies after 5 wrong tries, and can be resent every 60 s. Stored only as HMAC-SHA256 with a pepper. Say this precisely, because it is a strength. |
| 6 | "Forgotten ID … token lets the user access a resource and be marked attended" | A 6-digit booking code is created and shown, but **nothing looks a booking up by code or marks attendance with it.** |
| 6, 15 | "Admin provides a substitute resource or cancels"; "Unavailable Resource Handling …"; an empty "Special Resource Request" row | **Not built.** There is no admin role, and no screen uses `bookings_needing_attention`. Fill the empty row or remove it. |
| 14 | "Staff book any"; "Update … on active bookings" | Staff book for **themselves or a student**. Only **Booked, non-session** bookings can be rescheduled. |
| 22 | "Complementary suppression & retention schedule needed — Implemented & tested" | Retention rules are **built and tested** but run **only when someone runs the CLI**. Complementary suppression is **not built**. Split this into two rows. |
| 23 | "Simulated login; no automated UI tests yet" | **9 test files** drive pages with Streamlit `AppTest`. Real sign-in exists, although mock login stays on by default. The "50 vs 30" session-cap mismatch is **still true**. |
| 24 | Next steps: accessibility, retention, UI polish | Retention is done. Replace it with hosting hardening, SSO-only sign-in, a scheduler, and the accessibility audit. |
| 21 | Commits 15 / 15 / 2 / —, "[To be completed]" | Non-merge commits on `main`: wuttada 22, Prarthana Das 17, soms28 12, sakshigudaraddi1812 7, Dhruv Sharma 6, N0TSU5 6, Ansh Chawla 2. Map the GitHub handles to names and add the area each person owned, because commit counts undersell review and merge work. |
| Notes | Speaker notes | The notes are **attached to the wrong slides**: slide 2 carries notes about database integrity, slide 4 describes the dashboard (slide 16), and slide 5 describes exports (slide 17). Most slides have no notes. |
| All | Effects | No slide transitions anywhere. Only slide 3 has animations. |

---

## 2. What the deck is missing

### Must add
1. **Assumptions slide.** The top 8 from `docs/08_final_assumptions.md`, refreshed now that sign-in is real.
2. **Security architecture.** The title promises "Extended Security", but there is no security slide. Cover:
   - the three sign-in paths
   - scrypt hashing with a timing-safe dummy hash
   - lockout after 5 failed attempts for 5 minutes
   - one-time codes stored as hashes
   - permission checks in `PermissionPolicy` behind the `Endpoints` facade
   - `audit_log` + `auth_events`
   - where secrets live
   - the honest gaps listed in §4
3. **Runtime and hosting.** How the app runs (one process, one thread per browser session, the SQLite
   file), **why it isn't hosted**, and the checklist for hosting it (§3.1).
4. **Concurrency and integrity.** Two layers of clash protection plus the race tests (§3.3). This is
   your best reliability evidence, and the deck doesn't show it.
5. **Requirements status.** The old spec-audit slide was dropped. Bring it back with FR/NFR → status →
   test files, and re-run the NFR-05 benchmark.
6. **Real screenshots and a demo storyboard.** The walkthrough slides (14, 15) have no screenshots.
7. **Limitations and roadmap.** Use the code gaps in §4, plus the FastAPI / Next.js / Postgres path from `docs/06`.

### Should add
8. An **ER diagram** of the 22 tables, grouped by domain.
9. **Metric definitions** in plain words:
   - utilisation
   - underused (below 20%)
   - cancellation rate
   - pressure week (more than 1.5 × the median)
   - no-show rate
   - suppression (groups under 5)
10. **Data protection.** Google/Microsoft sign-in stores **real names and emails**, which contradicts
    "synthetic data only". Cover the DPIA, lawful basis, and retention (12 months, then deletion after 30 days' silence).
11. **Risk register.** The top 5 risks, each with an owner and a mitigation.
12. **References.**
    - UK GDPR
    - ICO anonymisation guidance
    - WCAG 2.2 AA (UK public-sector accessibility regulations apply to universities)
    - OWASP ASVS
    - Streamlit authentication documentation

---

## 3. Questions an architect will ask the team, with answers from the code

### 3.1 "Why isn't it hosted?"
**Say:** "On purpose. The prototype ships with demo-friendly defaults that would be unsafe on the internet."

| Fact | Evidence |
|---|---|
| It runs only locally | `PYTHONPATH=src streamlit run src/frontend/app.py`. `APP_BASE_URL` and the OIDC redirect default to `localhost:8501`. There is **no Dockerfile, CI pipeline or deploy config**. |
| Anyone could become Manager | `MOCK_LOGIN_ENABLED=1` by default, so the demo Manager account is one click away. `AUTH_AUTO_ENROL=1` with **role taken from the email prefix** (`manager.…` / `mgr…` → Manager), so any Google user called *manager.x@gmail.com* becomes a Manager. The Microsoft config uses the **`common`** endpoint, which accepts any tenant, including personal accounts. |
| Storage is fragile | One SQLite file, **no backups**, one writer at a time. Many hosts wipe the disk on restart. |
| Real personal data | Once real Google/Microsoft accounts sign in, real names and emails are stored, so a DPIA comes first. |

**Hosting checklist:**
- Turn mock login and auto-enrol off.
- Use a tenant-specific Microsoft endpoint (and check the `tid` claim), and remove Google.
- Serve over HTTPS behind a reverse proxy.
- Load secrets from the host's secret store.
- Use a persistent volume with nightly backups, or Postgres.
- Schedule the retention job.
- Hide error details from users.
- Add logging and a health check.
- Run CI on the tests before every deploy.

### 3.2 "How are secrets managed?"
- **Where they live:**
  - `.env` holds SMTP credentials, the OTP pepper, the app URL and the mock flags. It is loaded by hand (`set -a; source .env`).
  - `.streamlit/secrets.toml` holds the OIDC client IDs and secrets and the cookie secret.
- **Protection:** all of these are gitignored and their history is clean. Only the `.example` files are tracked. The exception is the committed Google secret in §0.
- **Good practice in the code:**
  - Passwords use scrypt (N=2¹⁴, r=8, p=1, 16-byte salt) with a constant-time compare.
  - Codes and link tokens are stored only as HMAC-SHA256 digests with a server-side pepper.
  - All random values come from Python's `secrets` module.
- **Gaps:**
  - There is no secret store and no rotation process.
  - If `AUTH_OTP_PEPPER` is unset, each process picks a random pepper, so pending codes break on restart or across processes.
  - The README suggests sending email through a personal Gmail app password.
  - When SMTP is off, **codes and sign-in links are printed to the server log**.

### 3.3 "How are multiple sessions handled?"
- **Separate sessions:** each browser tab gets its own Streamlit session in server memory. The app stores only `user_id`, and **re-loads the user and re-runs the directory check on every click**, so deactivated or re-roled users lose access immediately.
- **Refresh behaviour:**
  - Google/Microsoft sign-in **survives a refresh** through Streamlit's signed auth cookie.
  - Password, OTP and mock sign-in live only in that tab's memory, so a **refresh or a new tab signs the user out**.
- **No session controls:** there is no idle timeout, no maximum session lifetime, no limit on concurrent sessions, and no "sign out everywhere".
- **Two users, one slot:**
  - Writes use `BEGIN IMMEDIATE`, which allows one writer at a time.
  - 38 triggers reject overlaps and over-capacity.
  - The tests cover this: `test_two_connections_cannot_double_book`, `test_two_connections_cannot_both_take_the_last_seat`, `test_database_blocks_conflict_if_service_check_is_raced`.
- **Gap:** if a write waits more than SQLite's default 5 s, `database is locked` is raised, and the UI doesn't translate it. `Ui.show_error` re-raises unknown errors, and `client.showErrorDetails` is not set, so **the user sees the raw error and stack trace**. WAL mode and `busy_timeout` are not configured.

### 3.4 "How are processes handled?"
- **Execution model:** one Python process. Each session's page script runs top to bottom in its own thread on **every click** (Streamlit's rerun model).
- **Database connections:** a **new SQLite connection per rerun** (`Endpoints`), closed in `finally` and never shared between threads.
- **Startup:** `ensure_database` (`st.cache_resource`) migrates the schema and loads the directory once per process. **Two processes would both migrate at boot.**
- **No background workers:**
  - Retention is a manual CLI.
  - **Emails are sent inside the user's click**, with up to a 15 s SMTP timeout.
  - There is no queue and no retry.
- **Lost on restart:**
  - sessions, so password, OTP and mock users are signed out
  - pending codes, if the pepper is unset
  - the development email outbox, which grows without limit
- **Scaling out needs:** sticky sessions (websockets), a shared database (Postgres), a fixed pepper, migrations as a deploy step, and a scheduler.
- **Analytics** are recomputed on every rerun (no `st.cache_data`). That is fine at 3,000 bookings, but not at university scale.

### 3.5 Other questions to expect

| Question | Today | What to say or fix |
|---|---|---|
| How are schema changes deployed? | Hand-written step migrations from v1 to v9 run at app start. The v7 number collided across branches and needed a fix (PR #16). | Use a migration tool such as Alembic, run once per deploy, with upgrades tested in CI. |
| What if the database file is lost? | No backups. | Nightly `sqlite3 .backup`, or managed Postgres with point-in-time restore. |
| How would you know it's broken? | Only the email module logs anything. Security events go to `auth_events` / `audit_log`. There are no metrics or alerts. | Structured logs, error tracking, and an uptime check on `/_stcore/health`. |
| Brute force or email spam? | Per-ID lockout (5 tries → 5 min), 5 tries per code, 60 s resend gap. **No per-IP limit**, and registration and auto-enrol are unlimited. | Rate-limit at the proxy, add a CAPTCHA to registration, and turn auto-enrol off. |
| What does a user see on an unexpected error? | The raw exception and stack trace. | A generic message with a logged error ID, and `showErrorDetails = "none"`. |
| Are dependencies reproducible and safe? | `>=` version ranges, no lock file, no vulnerability scan, no CI. | A lock file (uv or pip-tools), `pip-audit`, and GitHub Actions running the 513 tests. |
| Is it accessible? | Custom CSS is injected. No keyboard or screen-reader audit has been done (NFR-06). | A WCAG 2.2 AA audit. |
| Time zones? | Naive local time throughout. | Store UTC and display Europe/London. |
| Why Streamlit, and what comes next? | Fast to build, and the `Endpoints` facade already separates the UI from the logic. | FastAPI over `Endpoints` with a Next.js UI (`docs/06`). |

---

## 4. Code gaps to state as limitations

| Priority | Gap |
|---|---|
| **High** | Unsafe sign-in defaults: mock login on, auto-enrol on, role guessed from the email prefix, Microsoft accepts any tenant, Google is allowed. |
| **High** | A Google OAuth secret is committed in a tracked file (§0). |
| **High** | No deployment pipeline. SQLite with no backups. |
| Medium | Raw errors and stack traces are shown to users. The database-locked error isn't handled. |
| Medium | Sessions never expire. Non-OIDC sessions are lost on refresh. |
| Medium | No scheduler: retention is manual, and email is sent inside the user's request. |
| Medium | No logging, metrics or alerts. |
| Medium | Hand-rolled migrations that run at startup. |
| Medium | No CI, lock file or dependency scanning. |
| Medium | Real names and emails arrive through OIDC, which contradicts "synthetic only". |
| Low | No complementary suppression. Special-access counts under 5 are shown. |
| Low | Booking-code check-in and substitute resources are claimed in the deck but not built. |
| Low | Seeded session capacity (50) is higher than the type maximum (30). |
| Low | Naive local time. |
| Low | Accessibility audit still pending. |

---

## 5. Stakeholder questions missing from the interview slides (5 and 6)

| # | Question | Why it matters for the architecture | Who |
|---|---|---|---|
| 1 | Where must the system run, and who supports it after launch? | Hosting, budget, support hours | LRM |
| 2 | Must sign-in be university SSO only? Who decides who is Staff or a Manager? | Removes mock login and auto-enrol; role source | LRM |
| 3 | Where do student, staff, course and room data come from? Should we import history from today's departmental systems? | Integrations, data migration | LRM |
| 4 | How many users, resources and bookings per term? When is the busiest moment? | Database choice, capacity | LRM |
| 5 | How long can it be down, and how much data could you afford to lose? | Backups, recovery targets, fallback | LRM |
| 6 | What does "overbooked" mean, and which decision does each report drive? | Metric design (still unanswered) | LRM |
| 7 | Who reads the reports, how often, and in what format (PDF, Excel, Power BI)? | Export design | LRM |
| 8 | How should attendance be captured: booking code at a desk, QR code, or a staff list? | Whether the booking code becomes check-in | LRM |
| 9 | When a resource becomes unavailable, who moves the bookings, and how are students told? | Substitute workflow, notifications | LRM |
| 10 | Who approves special-access requests, and how quickly? | Workflow and service levels | LRM |
| 11 | What would make this a success after one term? | KPIs | LRM |
| 12 | Which accessibility standard must we meet? Do disabled students need priority or reserved resources? | WCAG 2.2 AA, fairness rules | SSR |
| 13 | Is it acceptable for names and emails to come from Google/Microsoft accounts? Who signs off the DPIA? | Data protection | SSR |
| 14 | Is 12 months, then deletion after 30 days' silence, acceptable? Should students be able to opt out? | Retention | SSR |
| 15 | May the Manager see special-access groups smaller than 5? | The deliberate privacy exception | SSR |
| 16 | How do students want to find free space: phone, "free now near me", notifications? | Mobile UI, search | SSR |
| 17 | Fair-use limits, or penalties for repeated no-shows? | Quotas vs profiling concerns | SSR |
| 18 | How does a student dispute a booking or a no-show mark? | Audit visibility, appeals | SSR |

---

## 6. Proposed storyline for the new deck (about 20 slides)

| Part | Slides |
|---|---|
| 1 Discovery | Title · Problem · Stakeholders & needs · Interview decisions · **Assumptions** |
| 2 Design | **Own architecture diagram** · ER diagram · **Integrity & concurrency** · **Security architecture** · Privacy pipeline & retention |
| 3 Product | Demo storyboard · Booking flow (screenshots) · Manager analytics + metric definitions · Exports & privacy |
| 4 Quality & delivery | Testing (513 tests, race tests, AppTest, benchmark) · Requirements status · Process & contributions · **Runtime & hosting readiness** · Limitations & roadmap · Summary / Q&A |

### Motion plan
- **Morph** from each section divider into its first slide, with the title gliding into place.
- **Fade** on content slides.
- **Click-builds** on the diagrams:
  - layers appear one at a time
  - the race diagram shows two requests, then the trigger rejecting one
- Keep motion short (≤ 0.5 s).

### Palette
Taken from the app's own theme (`.streamlit/config.toml`), so the deck matches the product:
- primary `552D62`
- background `F8F6FA`
- text `2B2630`
