# Ethical, Privacy and Usability Review

Status reflects the current prototype source, not intended architecture. A
schema or written requirement alone does not enforce a safeguard, so each
status below names the module that enforces it, or says that none does yet.

| Issue | Risk | Mitigation in the prototype | Status |
|---|---|---|---|
| Data minimisation | The schema stores an institutional ID and display name as well as a booking reason. Names and unrestricted reason text can expose more personal or sensitive information than booking management needs. Display names are synthetic. | Synthetic account details only. The analytics query (`repositories.fetch_analytics_rows`) selects no user columns, so reports and exports are built from rows that carry no ID or name. The reason is required, capped at 200 characters (`validation.reason_errors`). Not yet done: the form does not tell users to avoid sensitive details, and display names and free-text reasons have not been reviewed against reason categories. | Partly implemented |
| Access control | A role label in a database does not itself prevent users from reading or changing other people's bookings. | Permissions are enforced in the service layer (`auth.py`, `booking_service.py`, `search_service.py`, `analytics_service.py`): Students manage only their own bookings, Staff manage any booking and delete Cancelled ones, and the Learning Resources Manager is read-only for bookings, analytics and reports. Login is simulated with seeded synthetic users. Tests: `test_auth.py`, `test_booking_service.py`, `test_services.py`. | Implemented |
| Retention | No retention period or automatic deletion/anonymisation process is defined; identifiable booking and audit data could remain indefinitely. | Agreed prototype policy (BR-40 to BR-44): 12 months after the booking date the user is sent a retention notice that their data will be deleted. If they agree, their booking records are deleted; if they opt out, the records are kept but irreversibly masked. With no reply within 30 days the default applies and the records are deleted. Audit rows linked to a booking follow its outcome; audit rows linked to no booking are purged once 12 months old. The notice is simulated (a `retention_notice` row, no real email). Implemented in `features/retention/retention_service.py` and run on demand with `python -m features.retention.retention_service`; it is not scheduled and does not run at app start. The Manager has a read-only, counts-only Data retention page (BR-45). Not yet done: a real email and a scheduler. | Implemented (manual run) |
| Anonymisation of reports and exports | Small groups or repeated filtered reports can reveal who used a resource. Booking and audit tables contain user-linked keys. | `PrivacyFilter.privacy_safe_group_summary` labels every department or course group with fewer than 5 bookings “suppressed”, never zero, and also suppresses small active or cancelled counts inside larger groups; `NoShowMetrics.rates_by_group` does the same for groups with fewer than 5 recorded bookings. The special-access figures are the exception: they are not suppressed (see the next rows). Reports and CSV exports are built only from the ID-free analytics frame, and every export is cut to an explicit column allow-list (`EXPORT_COLUMNS` in `features/analytics/analytics_service.py`). Not yet done: complementary suppression; differencing against visible totals is out of scope for this prototype (see `03_database_design.md`). Tests: `tests/features/analytics/`. | Partly implemented |
| Monitoring unused bookings | Booked resources that go unused block other students, but naming individual “misusers” would be surveillance, could penalise students with access, caring or wellbeing needs, and would break BR-29. Missing attendance records could also be mistaken for no-shows. | No-shows are reported only as a rate of student bookings per resource type, department and course (FR-24, BR-38), with no IDs or names, small groups suppressed, and unrecorded attendance kept out of the rate. The Manager can act at group level (reminders, booking limits, releasing unclaimed bookings) rather than against individuals. Tests: `tests/features/analytics/test_no_show_metrics.py`. | Implemented |
| Special-access resources | Only students on a department's list can book its special resources (BR-37). Showing who is on the list, or demand from a very small list, could identify students and reveal why they have access. | The Analytics page shows two charts: the number of students who can book each special department's resources, and active student bookings per listed student for each special resource (FR-25, BR-39). `AnalyticsRepository.fetch_special_access_counts` returns counts only, never user IDs. Accepted risk: small lists are not suppressed, so a department with only a few listed students shows their exact number and usage; the Manager should not combine this with other information to work out who they are. Tests: `tests/features/analytics/test_special_access_metrics.py`. | Implemented (accepted risk) |
| Fair representation by course and department | If course or department demand is not available, decision-makers may miss where pressure falls or exclude courses from planning. Suppression can also hide legitimate low-volume demand if presented as zero. | Group summaries are reindexed against every department and course in the reference tables, plus a “Not linked to a course” row, so no group is silently omitted; groups with no bookings are labelled “suppressed” rather than zero. The analytics and reports pages explain the suppression rule. Tests: `test_analytics.py`. | Implemented |
| Accessibility (NFR-06) | Core forms, navigation, and reports may be inaccessible to people who rely on keyboards, labels, or non-colour cues. | Form fields have visible labels, required fields are marked with `*`, and chart status is shown by text or symbols (`▼ underused`, `▲ pressure`, value labels) with a paired table for each chart. Streamlit widgets provide the keyboard basics. Not yet done: a verified keyboard-only pass over the core flows, and non-colour cues on every chart. | Partly implemented |
| Usability and safe data entry | Free-text reasons and unclear validation may encourage unnecessary disclosure or lead to incorrect bookings. | The reason is limited to the booking purpose, required fields are labelled, and `ValidationError` messages tell the user what to fix in plain language (`ui.show_error`). The new-booking form also offers only free start and end times for the chosen resource and date. | Implemented |

## CSV exports (T4-03)

The Reports page offers ten CSV exports. All of them come from
`export_tables()` in `src/features/analytics/analytics_service.py`, so every
export passes the same checks:

1. **Role check:** only the Learning Resources Manager may export (BR-07).
   Students and Staff receive `PermissionDenied`.
2. **No identifiers at source:** analytics rows are read by
   `repositories.fetch_analytics_rows()`, which selects no user IDs, names or
   contact details.
3. **Column allow-list:** each export is cut to the columns listed for it in
   `EXPORT_COLUMNS`, in that order. Any other column is dropped, and an empty
   period still produces the allow-listed headers (BR-29).
4. **Small-group suppression:** in the department and course exports, any group
   with fewer than 5 bookings, including 0, shows “suppressed” instead of a
   number. Within larger groups, active or cancelled counts under 5 are also
   suppressed (BR-30, `analytics.privacy_safe_group_summary()`).
   In the no-show export, any resource type, department or course with fewer
   than 5 recorded bookings is suppressed the same way (BR-38). The special-access export is not
   suppressed: it shows real figures for every department (BR-39, accepted
   risk).

| Export | Allow-listed columns |
|---|---|
| `resource_utilisation` | resource_name, resource_type, booked_minutes, available_minutes, utilisation, underused |
| `resource_frequency` | resource_name, resource_type, active_bookings |
| `cancellations` | group, total_bookings, cancelled_bookings, cancellation_rate |
| `weekly_demand` | week_start, active_bookings, pressure_limit, pressure_week |
| `busiest_days` | weekday, active_bookings |
| `busiest_times` | time, active_bookings |
| `department_demand` | department, total_bookings, active_bookings, cancelled_bookings |
| `course_demand` | course, total_bookings, active_bookings, cancelled_bookings |
| `no_show_rates` | grouping, group, recorded, no_shows, not_recorded, no_show_rate |
| `special_access_demand` | department, resource_name, eligible_students, student_bookings, bookings_per_student |

**Why no column ending in `_id` is exported:** an internal key such as
`booking_id` or `user_id` can be joined back to the bookings or users table to
identify a person.

**Tests:** `tests/test_exports.py` checks that every export has an allow-list,
that no allow-list contains an ID or personal column, that each export's
columns match its allow-list exactly, that no CSV contains an institutional ID,
seeded display name or e-mail address, that small and zero groups are
suppressed, that an empty period keeps its headers, and that only the Manager
can export.

**Known limitation:** complementary suppression is not applied, so a total
shown elsewhere could let a reader work out a hidden group's figure.

## Assumptions

- The 12-month retention period, the 30-day reply window and delete-on-no-reply are prototype policy choices, not an existing institutional retention requirement; confirm them with the university before use with real data. Deleting a booking removes it from analytics history, while masking keeps it.
- The current source files are the basis for implementation status; requirements and architecture documents describe intended behavior, not proof that it runs.
- “Implemented” means the safeguard exists in the source and has pytest coverage or is exercised by the pages; it is not a security or accessibility certification. Streamlit page behaviour has no automated browser tests.
