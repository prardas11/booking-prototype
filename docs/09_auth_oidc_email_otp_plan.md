# 09 – Sign-in: Google/Microsoft, password + email code (2FA), mock directory role check

Status: implemented on branch `feature/oauth-2fa-on-main`, cut from `main` @ `5be2964` (UI redesign).
Schema v6 → v7. Demo logins removed. The UI is main's redesign; only the sign-in and registration
cards gained the email-code step and the Google/Microsoft buttons.

## 1. Decisions

| Topic | Decision |
|---|---|
| SMS | Not built. Email is the only second factor and verification channel. |
| OAuth | Streamlit native OIDC (`st.login`, `st.user`, `st.logout`) for Google and Microsoft. Needs `streamlit[auth]` (Authlib) and `.streamlit/secrets.toml`. |
| Password route | University ID + password, then a 6-digit **email code** or a one-time **email link**. No session before step 2. |
| OIDC route | The provider authenticates the person, so there's no extra email code. |
| Directory check (mock) | On **every** sign-in and on every page load: the person is in `warwick_people`, `active = 1`, and the directory role equals the account role (Student / Staff / Manager). |
| New people (OIDC only) | Enrolled in the mock directory with a **mock role**: `MOCK_MANAGER_EMAILS` / `MOCK_STAFF_EMAILS`, else email name prefix `manager`/`mgr` → Manager, `staff` → Staff, else Student. `AUTH_AUTO_ENROL=0` turns this off. |
| Email domain | Any valid email (registration and directory loader). |
| Registration | Adds a **new** person to the registry: ID must be new (first digit → role: 1 Student, 2 Staff, 3 Manager), email must be unused. Existing IDs/emails are refused. |
| Mock login | Demo-account panel restored, plus "Sign in with a specific ID" mapping any registry ID to its person (account created on first use, marker `!mock`). `MOCK_LOGIN_ENABLED=0` turns it off. |

## 2. Where the code lives (refactored layers)

```
frontend/app.py, pages/sign_in_page.py, pages/registration_page.py   st.login / st.user / st.logout,
frontend/viewmodels/auth_view_model.py                               ?auth_token= link, session(user_id)
        │
endpoints/endpoints.py   start_sign_in, verify_sign_in_code, sign_in_with_link, resend_sign_in_code,
        │                sign_in_with_identity, register_account, current_user, directory_status
        │
features/auth/
  directory_check.py       DirectoryCheck       mock directory: active? role matches? mock role; enrol
  sign_in_flow_service.py  SignInFlowService    password → directory check → email code/link → session
  oidc_sign_in_service.py  OidcSignInService    st.user claims → directory check → account + link
  email_code_service.py    EmailCodeService     codes/links: hashed, expiry, attempts, cooldown
  email_notifier.py        EmailNotifier        Console (default) or SMTP
  auth_service.py          AuthService          scrypt password check + lockout (unchanged)
        │
repositories/
  user_repository.py   + session user, person by email, email_verified_at, contact, next ID
  auth_repository.py   AuthRepository: auth_challenges, auth_identities, auth_events
  schema.sql + migrations/v6_to_v7.sql, database.py migrate_to_current()
models/errors.py (SignInError, DirectoryRejected, OidcSignInError, ChallengeError, ResendTooSoon),
models/sign_in.py (PendingSignIn, IssuedChallenge, EmailMessage, DirectoryStatus)
```

## 3. How a new Staff member or Manager signs in

**Google / Microsoft**
1. They click "Continue with Google". `st.login("google")` runs, then the app receives `iss`, `sub`, `email`, `email_verified`.
2. The provider comes from `iss`. The email must be present, and Google must say it's verified.
3. **Directory check by email:**
   - Listed: use the directory role. Inactive → rejected.
   - Not listed: enrol with the mock role (e.g. `manager.jo@…` → Manager, ID 3xxxxxx; `staff.sam@…` → Staff, ID 2xxxxxx).
4. If they have no `users` row, one is created with that role and `password_hash = '!oidc'` (no password). `(provider, sub)` is linked in `auth_identities`.
5. `verify_account`: listed, active, role matches. Then `email_verified_at` is set, `LOGIN_SUCCEEDED` is recorded, and the session is created.

**Password + email code**
1. Register: ID + directory email (any domain) + 12-character password. The role is copied from the directory, and a verification code is emailed. Entering it signs them in.
2. Later sign-ins: ID + password (lockout) → **directory check** (`DIRECTORY_REJECTED` if inactive or the role changed) → code and link emailed → code or link → session.


## 4. Database (v7, additive only)

| Object | Purpose |
|---|---|
| `users.email_verified_at` | Set by a correct email code/link or an OIDC sign-in |
| `auth_identities(provider, subject → user_id)` | Google/Microsoft links, `UNIQUE(provider, subject)` |
| `auth_challenges` | Email codes/links, stored only as HMAC hashes, with expiry, failed attempts and `consumed_at` |
| `auth_events` | `OTP_SENT`, `OTP_FAILED`, `LOGIN_SUCCEEDED`, `OIDC_LINKED`, `OIDC_REJECTED`, `DIRECTORY_ENROLLED`, `DIRECTORY_REJECTED` |

`REGISTER` and `LOGIN_FAILED` stay in `audit_log`; its CHECK list is fixed, and changing it would mean rebuilding the table.
OIDC-only accounts use the marker `!oidc`, so the v6 rule "directory accounts have a password hash" holds without a `users` rebuild.

## 5. Configuration

`.streamlit/secrets.toml` (see `.streamlit/secrets.toml.example`): `[auth]` `redirect_uri`, `cookie_secret`;
`[auth.google]` / `[auth.microsoft]` `client_id`, `client_secret`, `server_metadata_url`.
Environment: `APP_BASE_URL`, `AUTH_OTP_PEPPER`, `AUTH_AUTO_ENROL`, `MOCK_MANAGER_EMAILS`, `MOCK_STAFF_EMAILS`, `SMTP_*`.

## 6. Tests (mirrored tree, no network)

`tests/features/auth/test_directory_check.py`, `test_sign_in_flow_service.py`, `test_oidc_sign_in_service.py`,
`test_email_code_service.py`, `test_email_notifier.py`; `tests/repositories/test_auth_repository.py`,
`test_database.py` (v6 → v7); `tests/endpoints/test_endpoints.py`; `tests/frontend/pages/test_sign_in_page.py`,
`test_registration_page.py` (AppTest: Staff/Manager password + code, inactive Staff, demo ID rejected).

## 7. Follow-ups
- Replace `DirectoryCheck` with the real directory (LDAP / Microsoft Graph) behind the same methods.
- A real Google/Microsoft sign-in needs client IDs. It hasn't been run end-to-end yet; the mapping is unit-tested.
- Role changes currently block sign-in ("ask an administrator"). An admin screen to update an account's role would close that loop.
