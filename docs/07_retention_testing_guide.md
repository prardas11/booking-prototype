# Testing Guide: Data Retention (BR-40 to BR-44)

How to check the retention feature, first with the automated tests and then by hand in the app.
The rules are in `docs/05_business_rules.md` (Retention section) and the policy is in
`docs/04_ethics_privacy_usability.md`.

## 1. Automated tests

```text
python -m pytest tests/features/retention tests/repositories \
    tests/endpoints tests/frontend/pages/test_home_page.py
```

| Area | File | Covers |
|---|---|---|
| Rules | `tests/features/retention/test_retention_service.py` | Cut-off date, who is notified, reply rules, 30-day default, delete and mask outcomes, rollback on failure, audit-row purge, masking of slot, course and on-behalf-of bookings |
| Command line | `tests/features/retention/test_retention_cli.py` | Issue then delete, default date, migrating an older database first |
| Schema | `tests/repositories/test_database.py` | v8 to v9 migration, chain from v7 to v9, settled notice cannot keep its user |
| Masked accounts | `tests/repositories/test_user_repository.py` | Masked placeholders are not found by ID and cannot be signed into |
| Endpoints | `tests/endpoints/test_endpoints.py` | Notice, reply and run through `Endpoints` |
| Home page | `tests/frontend/pages/test_home_page.py` | Buttons shown, reply recorded, nothing shown without a notice |
| Manager page | `tests/frontend/pages/test_retention_page.py` | Counts shown with no buttons or names; other roles refused |

Run the whole suite with `python -m pytest`.

## 2. Manual test in the app

**Warning:** a retention run deletes bookings. Seeded data is from 2025, so it is already
past 12 months and a run would eventually delete all of it. Always work on a copy.

### Set up

```text
cp data/bookings.db /tmp/retention-demo.db
cd src && python -m features.retention.retention_service --db /tmp/retention-demo.db
```

The second command migrates the copy to version 9 and sends a notice to everyone with a due
booking. It prints `Notices issued: N`.

Start the app against the copy:

```text
cd ..
BOOKING_DB_PATH=/tmp/retention-demo.db PYTHONPATH=src streamlit run src/frontend/app.py
```

### Process replies

Replies are applied only when you run the command again, not when the button is clicked:

```text
cd src && python -m features.retention.retention_service --db /tmp/retention-demo.db
```

Add `--today YYYY-MM-DD` to move the clock. Students who have not replied are handled only
after 30 days, so use a date 30 or more days after the notice. This also affects every other
seeded user in the copy.

### Test cases

Use a different Student for each case. `STU000031` has 27 bookings.

| # | Steps | Expected |
|---|---|---|
| 1 | Sign in as a demo Student and open **Home** | An "Old booking data is due for deletion" panel shows the booking count and a reply-by date 30 days after the notice |
| 2 | Click **Opt out** | "Your reply has been recorded". The panel shows "Your reply: Opt out" |
| 3 | Click **Agree to deletion** on the same panel | The reply changes to Agree. Changing is allowed until processing |
| 4 | Run the command (no `--today`) | Output lists the replied notices as deleted or masked. Unreplied ones are untouched |
| 5 | Agreed student: open **Manage booking** and **Find bookings** | Their old bookings are gone and the Home panel no longer appears |
| 6 | Opted-out student: open **Find bookings** | Their old bookings no longer appear, because the booking is no longer theirs |
| 7 | Sign in as a Manager and open **Bookings** | The opted-out bookings are still listed, with "Masked student" (and "Masked staff" where Staff booked), reason "Masked", and the original department and course |
| 8 | Manager: open **Analytics** | Totals are the same as before the run for the masked bookings |
| 9 | Run with `--today` 31 days after the notice | Unreplied students' bookings are deleted (the default) |
| 10 | Sign in as a student with a recent booking only | No panel appears |
| 11 | Look at the demo account list on the sign-in page | No "Masked" accounts are listed |
| 12 | Run the command a second time | `Notices issued: 0` and nothing further deleted for settled notices |
| 13 | Delete a Cancelled booking as Staff, then run the command with `--today` more than 12 months later | `Audit rows purged` is at least 1 and the `DELETE` audit row is gone |
| 14 | Try to sign in with a masked ID (for example `STU900001`) | The account is not found |
| 15 | Sign in as a Manager and open **Data retention** in the sidebar | Counts for due, open, replied, ready-to-process and settled notices. No names, IDs or buttons. After steps 4 and 9 the settled numbers rise and the open numbers fall |
| 16 | Sign in as a Student or Staff | There is no **Data retention** entry in the sidebar |

### Check the database

```text
sqlite3 /tmp/retention-demo.db "select outcome, response, bookings_affected, user_id
  from retention_notice where outcome is not null limit 10"
sqlite3 /tmp/retention-demo.db "select count(*) from users where is_masked = 1"
sqlite3 /tmp/retention-demo.db "select count(*) from retention_override"
```

- `user_id` is empty on every settled notice.
- `response` is empty where the 30-day default applied.
- `is_masked = 1` accounts exist only after an opt-out.
- `select count(*) from audit_log where booking_id is null and date(changed_at) <= date('now','-12 months')` is 0 after a run.
- `retention_override` is empty after every run.

### Reset

Copy `data/bookings.db` over `/tmp/retention-demo.db` again and repeat from Set up.

## 3. Known limits

- The notice is a database row. No email is sent.
- Nothing schedules the run; it is always started by hand.
