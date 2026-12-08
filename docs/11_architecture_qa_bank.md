# Architecture Review: Weak Points, Assumptions and Q&A Bank

- **Code:** `main` @ `f36c37b`.
- **Checked on 4 Dec 2026:**
  - 513 tests pass.
  - The analytics benchmark takes **0.079 s** for 3,000 bookings, against a target of under 2 s.
  - All experiments ran on throwaway databases. Nothing in `data/` was changed.

**How to answer in the viva:** say *what we built → why → its honest limit → what we'd do next*. Examiners
reward a team that knows its limits more than one that claims to have none.

**Rehearse these first:** Q1, Q7, Q17, Q25, Q29, Q36, Q39, Q45, Q51, Q52, Q53, Q68.

---

## 1. The architecture on one page

```
Browser tab ──websocket──► Streamlit server (one Python process)
                             one session and one script thread per tab; the page re-runs on every click
                             ▼
frontend/      pages (views) + viewmodels          MVVM; only this layer imports streamlit
                             ▼
endpoints/     Endpoints facade                    the only way in; one instance + one SQLite connection per rerun
                             ▼
features/      auth · bookings · analytics ·       rules and PermissionPolicy checks
               retention · resource_access ·
               suggestions · setup
                             ▼
repositories/  all SQL, parameterised              BEGIN IMMEDIATE transactions; only layer importing sqlite3
                             ▼
SQLite         data/bookings.db, schema v9         22 tables · 6 views · 38 triggers re-check the core rules
Config         .env + .streamlit/secrets.toml      both gitignored
Directory      data/warwick_people.csv             5,000 synthetic people, loaded at startup
```

| Fact | Value |
|---|---|
| Source | About 14,400 lines in `src/`, of which about 3,400 are SQL |
| Tests | **513**: auth 121, database 98, analytics 71, bookings 70, retention 32, UI pages 26 (Streamlit `AppTest`), chart rendering 13, endpoints 11, architecture 9, others 62 |
| Architecture tests | `tests/test_layer_boundaries.py` checks that: imports follow the layer chain; features depend only along declared edges; only `repositories` imports `sqlite3`; only `frontend` imports `streamlit`; viewmodels don't import `streamlit`; each module has one class named after its file; tests mirror the source tree |
| Performance | 0.079 s for all analytics on 3,000 bookings (retrieval 0.005 s + analysis 0.074 s) |
| Sign-in routes | Google/Microsoft (OIDC), ID + password + email code or link, mock login, self-registration |

### Strengths to lead with
- **Layered design enforced by tests.** The UI can be replaced, because everything goes through `Endpoints`.
- **Rules enforced twice:** once in the services, which give friendly messages, and again in 38 database triggers, which hold even when two sessions race. Two-connection race tests prove it.
- **Careful sign-in cryptography:**
  - scrypt password hashing with constant-time comparison
  - a dummy hash check, so response time doesn't reveal which IDs exist
  - email codes stored only as HMAC digests, single-use, expiring, with an attempt limit
  - all random values from Python's `secrets` module
- **Privacy built into the analytics:**
  - the analytics data contains no identifiers
  - groups under 5 show "suppressed"
  - CSV exports are restricted to fixed column lists
- **Accountability and retention:** an audit trail of every booking change, sign-in events, and a retention workflow with notice, consent and a default outcome.

---

## 2. Weak points, ranked by severity if the system were hosted for real users

| # | Severity | Weak point | Evidence | Fix |
|---|---|---|---|---|
| W1 | **Critical** | **Anyone can self-register as Staff or Manager.** Registration takes the role from the first digit of an ID *the user types* (1 = Student, 2 = Staff, 3 = Manager), adds that person to the registry and creates the account. After verifying their own email, they're in. This works **even with mock login and auto-enrol switched off.** | `src/config.py:108`, `src/features/auth/registration_service.py:46`, `:82` | Make the registry read-only and fed from the real directory. Allow self-registration only for people already listed, or remove it in favour of SSO. |
| W2 | **Critical** | **Mock login is on by default.** The demo panel and "sign in with a specific ID" log anyone in as any person, Managers included, with no password. | `src/config.py:111`, `src/features/auth/sign_in_flow_service.py:183` | Default it to off, and refuse to start with it on unless `APP_BASE_URL` is localhost. |
| W3 | High | **Google/Microsoft auto-enrolment guesses the role from the email name**: `manager.…` or `mgr…` becomes Manager, `staff.…` becomes Staff. The Microsoft example config uses the `common` endpoint, which accepts any organisation and personal accounts. | `src/config.py:71`, `:98`; `src/features/auth/directory_check.py:40`, `:140`; `.streamlit/secrets.toml.example` | Turn auto-enrol off. Use the tenant-specific Microsoft endpoint, check the `tid` claim, and drop Google. |
| W4 | High | **A real-format Google OAuth client secret is committed** in the tracked `.streamlit/secrets.toml.example`. It was added in commit `0d0fa3a` and is on `origin/main`. The repo is private. | `git log -S GOCSPX` | Reset the secret in Google Cloud Console, restore the placeholders, and add secret scanning. |
| W5 | High | **HTML injection on the dashboard.** The attendee's display name is inserted into `st.markdown(..., unsafe_allow_html=True)` without escaping. Names come from self-registration or Google/Microsoft profiles, so users control them. A student with a crafted name injects HTML into the dashboard of the Staff member who booked for them. Every other HTML sink in `ui.py` uses `escape()`. | `src/frontend/pages/home_page.py:72-82` | Use `escape()` on the name and resource name, or drop `unsafe_allow_html`. Treat it as cross-site scripting (XSS) until proven otherwise. |
| W6 | High | **A busy database shows users a stack trace.** When two sessions write at once, the second waits SQLite's default 5 s, then gets an untranslated `sqlite3.OperationalError: database is locked`. Reproduced: 5.2 s. `Ui.show_error` re-raises unknown errors, and Streamlit 1.67 defaults to `client.showErrorDetails = "full"`. | `src/repositories/database.py:217-221`, `src/frontend/ui.py:466-478` | Translate the error into "busy, please try again" with one retry. Enable WAL mode and a busy timeout. Set `showErrorDetails = "none"`. |
| W7 | Medium | **Session lifetime is uneven.** Password, email-code and mock sessions live only in that tab's server memory, so a refresh or new tab signs the user out. Google/Microsoft sessions persist through Streamlit's signed cookie for **30 days**. There is no idle timeout, no server-side revocation, and no "sign out everywhere". The mitigation is that every click re-checks the directory. | `src/frontend/app.py:26`, `src/features/auth/sign_in_flow_service.py:158`, Streamlit `AUTH_COOKIE_MAX_AGE_SECONDS` | Use a server-side session table with an expiry once the app moves to an API, and a shorter cookie lifetime for Staff and Managers. |
| W8 | Medium | **One process holding state in memory.** Sessions, the development email outbox, and the per-process pepper (when `AUTH_OTP_PEPPER` is unset) all live in memory. Migrations and the directory load run inside the web process at first page view. Email is sent synchronously inside the user's click (15 s SMTP timeout). There is no scheduler. | `src/features/auth/email_code_service.py:22`, `src/frontend/app.py:43`, `src/features/setup/setup_service.py` | Fix the pepper, run migrations as a deploy step, use a background worker for email and retention, and sticky sessions if scaled out. |
| W9 | Medium | **Fragile storage.** SQLite uses the rollback journal (`journal_mode=delete` and `busy_timeout=5000`, both verified), allows one writer at a time, has **no backups**, and lives on local disk. **If the database file goes missing, the app silently creates a fresh demo database with demo accounts.** | `src/repositories/database.py:67`, `src/features/setup/setup_service.py` (`if not self.db_path.exists(): seed`) | Postgres, or WAL plus nightly backups. Never auto-seed in production. |
| W10 | Medium | **Permission gaps outside the booking path.** | `src/endpoints/endpoints.py:244`, `src/features/auth/permission_policy.py:31` | Every facade method should take the caller and check permission. Scope reviewers to their own department. |
| | | • `Endpoints.students()` returns every student's name and ID with no role check. Only the UI stops other roles calling it. | | |
| | | • Managers, described as "read-only", can approve special-access requests, which is a write. | | |
| | | • Any Staff member can approve requests for any department. | | |
| | | • The facade trusts the `User` object it is given. That is safe in one process, but not behind an HTTP API. | | |
| W11 | Medium | **The special-access model has holes.** | `src/repositories/resource_repository.py:75`, `src/features/bookings/booking_service.py:82`, `src/repositories/schema.sql:430` | Add an explicit "restricted" flag on the department or resource, and check the attendee as well as the booker. |
| | | • "Restricted" is implicit: a department counts as special only while it has at least one access row. Remove the last row and its labs open to every student. | | |
| | | • When Staff book on behalf of a student, the student's access list is skipped. The service checks the booker, and the trigger fires only when both booker and attendee are students. | | |
| W12 | Medium | **Privacy leaks.** | `src/features/analytics/special_access_metrics.py:4`, `src/frontend/pages/resource_access_page.py:115` | Suppress below 5 everywhere, add complementary suppression, use reserved domains for fixtures, and carry out a DPIA. |
| | | • Special-access figures are shown even for groups under 5. Reviewers also see requesters' names and IDs, so "1 eligible student, 7 bookings" reveals one person's usage. | | |
| | | • No complementary suppression. | | |
| | | • "Synthetic only" is no longer true: your local database already holds **4 Gmail accounts and 1 Google identity**. | | |
| | | • The synthetic directory uses 5,000 invented people at the real `warwick.ac.uk` domain. | | |
| W13 | Medium | **Retention gaps.** It runs only when someone runs the CLI. It covers bookings and audit rows with no booking, but **not** `auth_events` (IDs and sign-in history), `auth_challenges`, `auth_identities`, accounts or registry entries. Masked bookings keep the date, time, resource, department and course. | `src/features/retention/retention_service.py` | A scheduled job with an alert if it hasn't run, and a retention period for every personal table. |
| W14 | Medium | **No observability.** Only the email module logs anything. There are no request or error logs, metrics or alerts. With SMTP unset, **codes and one-time links are written to the log.** | `src/features/auth/email_notifier.py:52` | Structured logs, error tracking, a health check, and no secrets in logs. |
| W15 | Medium | **No delivery pipeline.** No Dockerfile, CI, lock file or dependency scan, and dependencies use `>=` ranges. | `pyproject.toml` | GitHub Actions running the tests, a lock file, and `pip-audit`. |
| W16 | Low | **Hand-rolled migrations** (v1→v9 step scripts) run at startup. Two branches both used "v7" (fixed in PR #16). | `src/repositories/database.py` | Alembic, or a versioned migration table tested in CI. |
| W17 | Low | **Naive local time** everywhere (`datetime.now()`, `datetime('now','localtime')`). | services, schema | Store UTC and display Europe/London. |
| W18 | Low | **The deck claims features that aren't built:** booking-code check-in and substitute resources. As a credential, a 6-digit code without rate limiting would be guessable. | `src/features/bookings/booking_service.py` | Build them or remove the claims. Rate-limit any code lookup. |
| W19 | Low | **Abuse controls apply per account only.** Five failed logins lock that ID for 5 minutes, which also lets anyone lock a known ID out. There is no per-IP limit, and registration is unlimited. | `src/features/auth/auth_service.py` | Rate-limit at the proxy and add a CAPTCHA to registration. |
| W20 | Low | Seeded session slots allow 50 places, but the Academic Support Session type maximum is 30. | `src/repositories/seeder.py:103` | Align the seed with the type maximum. |

---

## 3. Assumptions we are relying on

| # | Assumption | Where it's built in | If it's false | How to de-risk it |
|---|---|---|---|---|
| A1 | One server process on one machine, with few people saving at the same moment | SQLite, in-memory sessions, startup migrations | Lock timeouts become stack traces, and the app can't scale out | Postgres, WAL, sticky sessions |
| A2 | **Nobody can choose their own role** | Role checks against the registry | **Already false**: self-registration, mock login and email-prefix auto-enrol all let users pick a role | A read-only directory feed and SSO |
| A3 | The registry is the truth about who is active and in which role | `DirectoryCheck` on every click | It's a synthetic CSV, loaded once, never refreshed, and the app writes to it | A nightly sync from the real directory, with no app writes |
| A4 | An email address belongs to one person, never changes, and only they can read it | OIDC mapping, email codes as the second step | Shared or recycled emails link the wrong account. A compromised inbox gives away both sign-in steps. | Link by the provider's immutable subject + tenant. Use the university's MFA for Staff and Managers. |
| A5 | Emails arrive within 10 minutes | Code expiry | Users can't sign in | Resend, delivery monitoring, a university mail relay |
| A6 | Server time is campus time, in one time zone | Naive datetimes | Wrong "today", attendance and retention cut-offs | UTC + Europe/London |
| A7 | Every write goes through our code | Triggers, the `retention_override` flag | Anything with access to the file can switch off the delete guard or change any data. SQLite has no user permissions. | Database roles in Postgres |
| A8 | Someone runs the retention job regularly | CLI | Data kept longer than the policy allows (UK GDPR) | A scheduler plus an alert |
| A9 | The Manager may see small special-access numbers and the requesters' names | Analytics + review page | Individual usage becomes identifiable | Suppress everywhere, or a separate reviewer role |
| A10 | Display names and booking reasons are harmless text | One unescaped HTML sink | HTML injection | Escape all output |
| A11 | Staff are trusted: any Staff member can approve any department and book special labs for any student | `PermissionPolicy` | Misuse can be audited but not prevented | Department scoping |
| A12 | Volumes are small (thousands of bookings) | Analytics recomputed on every click, `fetch_resources()` loops | Slow pages at university scale | Caching, aggregation in SQL, pagination |
| A13 | A booking takes one resource, whole; capacity is informational | `booking_resource.quantity = 1` | Seat-level lab sharing can't be modelled | Seat or quantity booking |
| A14 | The data is synthetic | Deck, docs | **Already false locally** (Gmail accounts) | DPIA, purge test accounts |
| A15 | Identity providers vouch for users (Google `email_verified`, any Microsoft tenant) | `oidc_sign_in_service.py` | Any outsider can sign in | A tenant allow-list |
| A16 | Running locally is enough for the assessment | No deploy artefacts | Hard questions about hosting, and no remote demo | Docker + the hosting checklist (Q46) |

---

## 4. Question and answer bank

The format is **Q** → **A** (the answer to give), then *If pushed* (the follow-up and its honest limit).

### A. Architecture and design

**Q1. Walk us through the architecture.**
**A.** It's MVVM on Streamlit over a layered back end:
- **Views and viewmodels** in `frontend/`.
- **The `Endpoints` facade**, the only way into the logic.
- **Feature services** in `features/`, which hold the rules and permission checks.
- **Repositories**, which hold all the SQL.
- **SQLite**, where 38 triggers re-check the core rules.

Each click creates one `Endpoints` with one database connection. Nine architecture tests fail the build if a layer skips its neighbour, if anything outside `repositories` imports `sqlite3`, or if anything outside `frontend` imports `streamlit`.
*If pushed (why MVVM in Streamlit?):* viewmodels keep page logic testable without a browser and keep Streamlit out of the logic. A different UI, such as FastAPI with Next.js, can reuse `Endpoints` unchanged.

**Q2. Why have a facade?**
**A.** It puts every operation the UI can perform in one place. The UI never touches services or repositories directly. It's easy to put an HTTP API in front, and the facade has its own tests (11).
*If pushed:* some read methods, such as `students()`, take no user and so check no permissions. Behind an API, every method must take the authenticated caller (W10).

**Q3. Why enforce rules in both Python and the database?**
**A.** Python gives clear messages and does the permission checks. The triggers guarantee the rules even when two sessions race or data is written another way. Trigger error codes (`booking_conflict`, `slot_full`, …) are mapped back to friendly messages.
*If pushed:* the cost is duplicated logic, and 38 triggers are SQLite-specific and harder to read. In Postgres, an exclusion constraint would replace the overlap triggers.

**Q4. Why Streamlit and SQLite?**
**A.** The brief asked for a Python prototype with a relational database and simple visualisation, delivered in three weeks. Streamlit gives a web UI with no front-end stack. SQLite is transactional, file-based and needs no setup. We used parameterised SQL with the standard `sqlite3` module (NFR-04).
*If pushed:* the limits are the rerun model, per-process state, and one writer at a time. That is why the next step is FastAPI with Postgres.

**Q5. How does a click become a database write?**
**A.**
1. The user clicks, and Streamlit re-runs the page script in that session's thread.
2. `App.run` loads the user from `session_state["user_id"]` and re-checks the directory.
3. The page calls the viewmodel, which calls `Endpoints`, which calls `BookingService.create_booking`.
4. The service checks permissions, validation, special access and slot rules, and runs a conflict pre-check.
5. A `BEGIN IMMEDIATE` transaction inserts the booking, its resource row and its audit row.
6. The triggers re-check the rules, and the transaction commits.
7. The page shows the booking code.

The connection closes in `finally`.

**Q6. How do you stop the architecture decaying?**
**A.** With the architecture tests listed in §1. They run with the normal test suite, so a forbidden import fails the build.

**Q7. What is the biggest architectural weakness?**
**A.** The trust boundary around identity. A user's role comes from data the user can influence: the ID prefix at self-registration, the email-name prefix at auto-enrol, and mock login (W1–W3). The second weakness is that everything assumes one process and one SQLite file.

**Q8. How would you evolve it into a production system?**
**A.**
- Keep `features/` and `repositories/`.
- Put FastAPI over `Endpoints`, with every method taking the authenticated caller.
- Build a Next.js UI.
- Move to Postgres, with an exclusion constraint for overlaps and Alembic for migrations.
- Allow only SSO through the university's Microsoft tenant, with a read-only registry synced from the directory.
- Add a background worker for retention and reminders.
- Add containers, CI/CD, logging and metrics.

### B. Data and database

**Q9. What data do you store?**
**A.** 22 tables:
- **Reference:** departments, courses, locations, resource types, resources, closures and sessions.
- **People:** `users`, `warwick_people`, `warwick_students`.
- **Bookings:** bookings, booking resources and statuses.
- **Access:** access lists and access requests.
- **Retention:** notices and the override flag.
- **Audit and security:** `audit_log`, `auth_login_attempts`, `auth_identities`, `auth_challenges`, `auth_events`.

The personal data is names, emails, university IDs, booking reasons and sign-in history.

**Q10. How do you prevent double booking?**
**A.** In two layers. A conflict pre-check gives a friendly message, and the `bookings_no_active_overlap_*` triggers run inside a `BEGIN IMMEDIATE` transaction. The rules:
- Two bookings overlap when `new_start < existing_end AND new_end > existing_start`.
- Cancelled bookings don't block.
- Back-to-back bookings are allowed.
- Places in the same session don't conflict with each other.

**Q11. Why are dates and times stored as text?**
**A.** SQLite has no date type. ISO text sorts correctly, and CHECK constraints validate the format (`GLOB` plus a `date()` round-trip).
*If pushed:* there are no time zones (W17).

**Q12. How do you handle schema changes?**
**A.** We use `PRAGMA user_version` with step scripts from v1 to v9. They are applied at startup one step at a time, with a foreign-key check after each.
*If pushed:* the scripts are hand-rolled, two branches both used "v7" (fixed in PR #16), and they run inside the web process. Production would use Alembic, run once per deploy and tested in CI.

**Q13. What if the database file is deleted or corrupted?**
**A.** Honestly, the app silently creates a fresh **demo** database on its next start, and there are no backups (W9). Production would have nightly backups or Postgres point-in-time restore, and would never auto-seed.

**Q14. Why is `booking_resource` many-to-many when a booking uses one resource?**
**A.** The schema allows several resources and quantities per booking for the future, but the application uses one resource with quantity 1. This is deliberate headroom, and it's documented as an assumption.

**Q15. Which indexes support the main queries?**
**A.**
- the overlap check, on (date, start, end, status)
- bookings by user and date
- bookings by slot
- bookings by booked-for user
- a unique booking code
- the audit log by booking, and by actor and time
- sign-in challenges by user and time

**Q16. How do you guarantee every change is audited?**
**A.** The audit row is written in the same transaction as the change, so either both are saved or neither is. For a delete, the audit row is written first. Its foreign key becomes NULL afterwards, and the summary keeps the details.

### C. Concurrency and integrity

**Q17. Two students book the last place at the same moment. What happens?**
**A.** Each session has its own thread and its own connection. `BEGIN IMMEDIATE` makes the second writer wait. The first commits, and the second's insert hits a trigger (`booking_conflict` or `slot_full`) and gets a friendly message. This is tested by `test_two_connections_cannot_double_book`, `test_two_connections_cannot_both_take_the_last_seat` and `test_database_blocks_conflict_if_service_check_is_raced`.
*If pushed:* if the first write holds the lock for more than 5 s, the second user sees an untranslated "database is locked" error with a stack trace. We reproduced this. The fix is in W6.

**Q18. Why `BEGIN IMMEDIATE`?**
**A.** It takes the write lock at the start of the transaction, so a check followed by an insert can't interleave with another writer. It also avoids the lock-upgrade failures of SQLite's default deferred transactions.

**Q19. What about the same user in two tabs?**
**A.** They are two independent sessions. The database is the source of truth, so a stale screen is caught when the user saves. A password sign-in must be repeated in the new tab; a Google or Microsoft sign-in carries over through the cookie.

**Q20. How do you move a booking to another resource without tripping the overlap trigger?**
**A.** A savepoint tries changing the resource first, then the times first. If both orders conflict, it rolls back and asks the user to cancel and rebook (`BookingMoveConflict`).

**Q21. Can the retention job bypass the integrity rules?**
**A.** Only through the `retention_override` flag, which the job sets and clears inside one transaction. Other connections never see it because it is never committed.
*If pushed:* SQLite has no user permissions, so any code with the file could set it (A7).

### D. Sessions and authentication

**Q22. How do users sign in?**
**A.** There are four routes:
- **Google or Microsoft**, through Streamlit's OIDC (`st.login`), mapped to an account after a directory check.
- **A 7-digit ID and password** (scrypt), followed by a 6-digit email code or a one-time link.
- **Mock login**, for demos.
- **Self-registration**, followed by email verification.

**Q23. How are passwords stored?**
**A.** With scrypt (N=2¹⁴, r=8, p=1), a 16-byte random salt and a 64-byte hash, compared in constant time. When the account doesn't exist, a dummy hash is checked anyway, so response time doesn't reveal which IDs exist, and the error message is the same. Passwords must have at least 12 characters and must not contain the email name.
*If pushed:* there is no breached-password check, and no MFA beyond email.

**Q24. How do the email codes work? Are they safe?**
**A.**
- **What is sent:** a 6-digit code from `secrets` and a 32-byte link token.
- **How it's stored:** only as HMAC-SHA256 with a server-side pepper, bound to the challenge ID.
- **Limits:** expires in 10 minutes, single use, dies after 5 wrong tries, 60 s between resends. Older open challenges are retired.

*If pushed:*
- Without `AUTH_OTP_PEPPER`, each process picks a random pepper.
- The link token travels in the URL, although it is removed from the address bar after use.
- With SMTP unset, codes are logged (W14).

**Q25. How are multiple sessions handled?**
**A.** Streamlit gives each tab its own session in server memory, and we store only `user_id` in it. Every click reloads the user and re-checks the directory, so deactivation or a role change takes effect on the next click.
- Google/Microsoft sessions survive a refresh through a signed cookie (30 days, SameSite=Lax).
- Password and mock sessions end on refresh or when the tab closes.
- Streamlit keeps a disconnected session for 120 s.

*If pushed:* there is no idle timeout, no "sign out everywhere", no limit on sessions, and no server-side session store. We'd add a session table with an expiry when moving to an API (W7).

**Q26. What stops brute-force attacks?**
**A.** The protections are:
- a per-ID lockout after 5 failures, lasting 5 minutes and stored in `auth_login_attempts`
- the dummy-hash timing check
- 5 tries per code
- a resend cooldown

*If pushed:* there is no per-IP limit. The lockout can be abused to lock out someone else's ID, and registration is unlimited (W19).

**Q27. Is an email code real two-factor authentication?**
**A.** It is a second step that proves control of the inbox. That is stronger than a password alone, but weaker than an authenticator app or a passkey, and a compromised inbox defeats both steps. For Staff and Managers we would rely on SSO with the university's MFA.

**Q28. What happens on log-out?**
**A.** The app clears the session keys and booking state. For Google/Microsoft users it also calls `st.logout()`, which clears the cookie. The provider's own session is not revoked.

**Q29. Can someone sign in as a Manager without being one?**
**A.** In the prototype, yes, in three ways:
- mock login, which is on by default
- self-registering with an ID that starts with 3
- Google/Microsoft auto-enrolment with an email name starting "manager"

These are demo conveniences, and they are exactly why we haven't hosted it. In production all three are off, sign-in is SSO only, and roles come from the university directory (W1–W3).

**Q30. Why not use the university's SSO directly?**
**A.** A student project has no access to the Warwick tenant. Streamlit supports Microsoft sign-in, and the code already maps provider identities to accounts. Switching means using the tenant-specific metadata URL, checking the `tid` claim, and turning the other routes off.

### E. Authorisation and roles

**Q31. Where are permissions enforced?**
**A.** In the feature services, through `PermissionPolicy.require(...)` before every write. The UI hides actions a user can't take, but it isn't trusted. Students can only read their own bookings, and `get_booking` returns "not found" rather than "forbidden", so the existence of other bookings doesn't leak.

**Q32. Is the Manager really read-only?**
**A.** For bookings, yes. However, Managers can approve or deny special-access requests, which is a write. We'd either move review to Staff of the owning department or document it as a deliberate exception (W10).

**Q33. Can Staff grant access to any department's labs?**
**A.** Yes. Any Staff member can approve requests for any department, and can book a restricted lab on behalf of any student, whether or not that student is on the list. Both are audited but not prevented (W10, W11).

**Q34. What can each role see about other people?**
**A.**
- **Students:** only their own bookings.
- **Staff:** all bookings, with attendee names and IDs, and the full student list for booking on someone's behalf.
- **Managers:** all bookings read-only, plus aggregate analytics. When reviewing access requests, they also see the requester's name and ID.

**Q35. How do you know the permission checks are complete?**
**A.** There are unit tests for each rule (121 auth tests) and tests for the endpoints.
*If pushed:* some facade reads have no user parameter, such as `students()`, and rely on the UI to restrict them.

### F. Secrets and configuration

**Q36. How are secrets managed?**
**A.**
- **SMTP credentials, the OTP pepper, the app URL and the feature flags** are environment variables in a gitignored `.env`, loaded with `set -a; source .env`.
- **The OIDC client secrets and the cookie secret** sit in a gitignored `.streamlit/secrets.toml`.
- **What git sees:** `*.bak` files are ignored and only the `.example` files are tracked. Neither `.env` nor `secrets.toml` has ever been committed.

*If pushed:* one real Google client secret was committed in the example file. We rotated it, restored placeholders and added secret scanning *(once you have done so)*. In production, a secret manager would inject separate secrets per environment, with rotation.

**Q37. What happens if a secret is missing?**
**A.**
- **No pepper:** each process picks a random one, so pending codes die on restart.
- **No SMTP:** emails go to the log.
- **No OIDC section:** that provider's button doesn't appear.

We should add a startup check that refuses to run a production configuration with the demo defaults.

**Q38. How do you configure different environments?**
**A.** Only through environment variables and `secrets.toml`, and the defaults favour development: mock login and auto-enrol are on. Production should reverse those defaults and fail closed.

### G. Processes, performance and scalability

**Q39. What is the process and threading model?**
**A.** One Python process. Streamlit runs each session's script in its own thread on every interaction. Each rerun opens and closes its own SQLite connection, never shared between threads. The first page load runs migrations and loads the directory, once per process (`st.cache_resource`).

**Q40. Is there any background processing?**
**A.** No. Retention is a manual CLI. Emails are sent synchronously inside the click, with a 15 s SMTP timeout. There is no queue, no retry and no reminders.

**Q41. How would it scale to the whole university?**
**A.** One process handles a seminar-sized demo. Scaling out would need:
- sticky sessions, because Streamlit uses websockets
- a shared Postgres database
- a fixed pepper
- migrations run as a deploy step
- a worker for email and retention
- cached analytics

**Q42. What is your performance evidence?**
**A.** For NFR-05, building all the analytics for 3,000 bookings takes 0.079 s: 0.005 s to retrieve and 0.074 s to analyse.
*If pushed:* that is one user on a laptop. Analytics are recomputed on every click, and `fetch_resources()` loads every resource to find one.

**Q43. What happens when the server restarts?**
**A.** Password and mock users are signed out, because their sessions are in memory. Google/Microsoft users carry on, thanks to the cookie. Pending codes die if no pepper is set. The database persists, because it is a file.

**Q44. Any memory concerns?**
**A.** Session state is held per tab, the development email outbox grows without limit, and analytics DataFrames are built on every Manager page view. All fine at prototype scale.

### H. Hosting, deployment and operations

**Q45. Why isn't it hosted?**
**A.** On purpose:
- **Sign-in defaults are unsafe online:** mock login, self-registration roles, auto-enrolment, and Microsoft accepting any organisation.
- **Storage:** SQLite has no backups.
- **Personal data:** real personal data needs a DPIA first.
- **Delivery:** there is no deployment pipeline.

Hosting is a production step, not a prototype one.
*If pushed:* free hosts such as Streamlit Community Cloud are public and wipe the disk on restart. We would need a university-approved host.

**Q46. What would it take to host it safely?**
**A.**
1. Turn off mock login, auto-enrolment and self-registered roles.
2. Use Microsoft SSO locked to the university tenant only.
3. Serve over HTTPS behind a reverse proxy with rate limits.
4. Load secrets from the host's secret store.
5. Use Postgres or a persistent volume with backups, and never auto-seed.
6. Run migrations as a deploy step.
7. Schedule the retention job.
8. Set `showErrorDetails = "none"`, add logs and a health check.
9. Run CI on the tests before every deploy.
10. Complete the DPIA and an accessibility audit.

**Q47. How would you deploy updates?**
**A.** Today it is a git pull and a restart. The target:
- CI runs the 513 tests, lint and a dependency audit.
- CI builds a container.
- Migrations run once.
- The app restarts with sticky sessions.
- Rollback is by image tag.

**Q48. How would you know it is down or misbehaving?**
**A.** Today, we wouldn't. Only email errors are logged, and security events go to database tables. The target is structured logs, error tracking, an uptime check on Streamlit's `/_stcore/health`, and an alert if retention hasn't run.

**Q49. What do users see when something breaks?**
**A.** For known errors, a plain-language message. For unknown errors, Streamlit shows the full exception and stack trace, which is its default. The fix is `showErrorDetails = "none"` plus a generic message with an error ID (W6).

**Q50. What about backups and recovery?**
**A.** There are none. A missing database is silently replaced with demo data (W9). The target is nightly backups, a restore drill, and recovery targets agreed with the stakeholders.

### I. Privacy, ethics and retention

**Q51. How do you protect privacy in the analytics?**
**A.** The analytics read data with no names, IDs, emails or reasons. Department, course and no-show groups under 5 show "suppressed". Only the Manager can see analytics, and the 10 CSV exports use fixed column lists.
*If pushed:* special-access counts are shown even below 5, and reviewers know who requested access, so individual usage can be inferred. There is also no complementary suppression (W12).

**Q52. Is the data synthetic?**
**A.** The seeded data is. Google and Microsoft sign-in store real names and emails, though, and our local database holds test Gmail accounts. Before any real use we need a DPIA, a privacy notice and a lawful basis.

**Q53. Explain your retention policy.**
**A.** A booking is reviewed 12 months after its date, and the person it belongs to gets a notice.
- **"Agree", or no reply within 30 days:** the booking is deleted, together with its audit rows.
- **"Opt out":** the booking is kept but masked. Its people are replaced with unlinked placeholder accounts, and its reason becomes "Masked".

Audit rows older than 12 months with no booking are purged. The Manager sees counts only.
*If pushed:* the job runs only manually. Sign-in events, challenges, identities and accounts aren't covered, and masked rows keep the date, time, resource, department and course (W13).

**Q54. Why let users opt out of deletion?**
**A.** Some people may want to keep their history, and masked rows keep their aggregate value. Whether opt-out is needed at all is a question for the stakeholder.

**Q55. Why ask for a booking reason? Isn't it risky?**
**A.** The brief asks for it. It is capped at 200 characters, excluded from analytics and exports, and masked at retention.
*If pushed:* free text could reveal health or disability information, so fixed categories would be safer.

**Q56. Is it accessible?**
**A.** Charts don't rely on colour alone: values are written as text and every chart has a matching table. The keyboard and screen-reader audit for NFR-06 hasn't been done, and the custom CSS needs a contrast check. The target is WCAG 2.2 AA.

**Q57. What are the ethical risks?**
**A.** The risks are surveillance through no-show tracking, unfair access through special lists, and exclusion without an accessibility audit. The mitigations are aggregates only, no-show statistics for students only, suppression, and retention.

### J. Testing and quality

**Q58. How do you test?**
**A.** With 513 pytest tests covering:
- services
- repositories and triggers (98 database tests)
- analytics and retention
- viewmodels
- 26 page tests using Streamlit `AppTest`
- 11 endpoint tests
- 9 architecture tests

They also include race tests with two connections, and use in-memory or temporary databases.

**Q59. Did you follow TDD?**
**A.** Partly. The history shows "test (failing)" → "feat" pairs for several features (T2-01 to T2-04, T4). Elsewhere, tests were written after the code.

**Q60. What isn't tested?**
**A.**
- real browser behaviour (rendering, keyboard)
- real SMTP and OIDC end to end
- load beyond two connections
- deployment
- security scanning

**Q61. What code-quality tooling do you use?**
**A.** No linter, type checker or CI is configured, and the architecture tests act as guard rails. Next we'd add ruff, mypy, pip-audit and GitHub Actions.

### K. Analytics and reporting

**Q62. How is utilisation calculated?**
**A.** Booked minutes divided by opening minutes, after removing closures and closed days. Overlapping session places are counted once. A resource is underused below 20%.

**Q63. How do you detect overbooking?**
**A.** Clashes are prevented, so we flag pressure weeks (more than 1.5 × the median weekly active bookings) and show a day-by-hour heatmap. We don't record failed booking attempts, so unmet demand is invisible. That is an open question for the stakeholder.

**Q64. Why does the default analytics period jump?**
**A.** The seeded data covers a past semester, so when recent data is sparse the default picks the most active 30 days.

### L. Process and teamwork

**Q65. How did you work as a team?**
**A.** In weekly sprints over three weeks, with feature branches, pull requests (up to #16), and commit messages that reference requirement IDs.

**Q66. What went wrong?**
**A.** Branches diverged on schema versions ("v7" was used twice, fixed in PR #16), the deck drifted from the code, and a secret was committed.

**Q67. What would you do differently?**
**A.** Decide the identity and trust model first, run CI from day one, share one migration numbering, keep secrets in a password manager, and record big decisions as short architecture decision records.

### M. Curveballs

**Q68. What would you do with one more week?**
**A.**
1. Close the identity holes: a read-only registry, mock login off, and SSO locked to the tenant.
2. Escape all output, hide error details, and translate lock errors with WAL enabled.
3. Schedule the retention job.
4. Add Docker and CI.
5. Host behind university SSO for a pilot.

**Q69. Isn't Streamlit unsuitable for production?**
**A.** For an internal tool with modest traffic it is workable: it has OIDC support and sessions. But the rerun model and per-process state limit both scaling and UX. Our facade lets us move to FastAPI and Next.js without rewriting the logic.

**Q70. Why should we trust your reports?**
**A.**
- The formulas are fixed and tested (71 analytics tests).
- The data can't contain clashes, because the triggers prevent them.
- Exports are limited to fixed columns.
- The benchmark shows the reports are fast.

The caveats are that the data is synthetic and the definitions still need stakeholder sign-off.

---

## 5. Quick fixes before the demo

These change several answers above from "known gap" to "fixed".

| Fix | Effort | Who |
|---|---|---|
| Reset the Google client secret, then restore the placeholders in the example file | 5 min | You (Google Cloud Console) |
| Escape the attendee and resource names in `home_page.py:72-82` | 1 line | Code |
| Set `client.showErrorDetails = "none"` in `.streamlit/config.toml` | 1 line | Config |
| Translate `sqlite3.OperationalError` in `Database.write_transaction` into "busy, please try again" | Small, plus a test | Code |
| Prepare a line on mock login and self-registration roles (or switch them off for the demo) | — | Team |
| Update the deck numbers: 513 tests, 22 tables / 6 views / 38 triggers, 0.079 s | — | Deck |
