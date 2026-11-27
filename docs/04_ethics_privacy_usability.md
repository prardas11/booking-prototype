# Ethical, Privacy and Usability Review

Status reflects the current prototype files, not intended architecture. The
schema and requirements describe several safeguards, but the application
modules are not yet implemented; a schema or written requirement alone does
not enforce a safeguard.

| Issue | Risk | Mitigation in the prototype | Status |
|---|---|---|---|
| Data minimisation | The schema stores an institutional ID and display name as well as a booking reason. Names and unrestricted reason text can expose more personal or sensitive information than booking management needs. Display names are synthetic and excluded from analytics and exports. | Use synthetic account details only. Keep the internal user key needed to associate a booking with its owner; do not collect real names or identifiers. Keep the required reason brief and tell users not to enter sensitive personal details. Review whether display names can be omitted and whether reason categories would meet the requirement. | Documented only |
| Access control | A role label in a database does not itself prevent users from reading or changing other people's bookings. The current schema includes Student, Staff, and Manager values, but does not enforce the agreed permissions. | Enforce permissions in service operations: Students may manage only their own bookings, Staff may manage any booking, and Learning Resources Manager is read-only for bookings, analytics, and reports. Use seeded synthetic users for the simulated login. | Documented only |
| Retention | No retention period or automatic deletion/anonymisation process is defined; identifiable booking and audit data could remain indefinitely. | Adopt a prototype rule: keep identifiable booking records for 12 months after the booking date, then delete them or irreversibly anonymise them; purge audit events after 12 months as well. This period preserves a full annual demand cycle while limiting unnecessary retention. Add and test a scheduled/manual cleanup process before storing real data. | Future work |
| Anonymisation of reports and exports | Small groups or repeated filtered reports can reveal who used a resource. Booking and audit tables contain user-linked keys. | Every CSV export is built from an explicit column allow-list that contains no names, institutional IDs, contact details or internal keys. Grouped exports show every group with fewer than 5 bookings (including 0) as “suppressed”. Only the Learning Resources Manager can export. See [CSV exports](#csv-exports-t4-03). Complementary suppression is not yet applied. | Implemented for CSV exports (T4-03) |
| Fair representation by course and department | If course or department demand is not available, decision-makers may miss where pressure falls or exclude courses from planning. Suppression can also hide legitimate low-volume demand if presented as zero. | Include demand summaries for every course and department in the reporting period, with groups under 5 bookings labelled “suppressed.” The schema has department/course reference tables, but the analytics implementation must ensure no course is silently omitted and explain suppression to readers. | Documented only |
| Accessible charts and controls | Colour-only distinctions, unclear labels, or mouse-only controls can make charts and the booking interface unusable for some people. | Charts in `visualization.py` never rely on colour alone: bar charts write each value beside its bar (suppressed groups show the word “suppressed” and no bar), and line charts give every series its own marker and line style plus a legend. Colours come from a colour-blind-safe palette. Every chart has a title and axis label. Keyboard access to forms, navigation and filters still has to be checked once the Streamlit pages are built. | Charts implemented (T4-02); keyboard check pending |
| Usability and safe data entry | Free-text reasons and unclear validation may encourage unnecessary disclosure or lead to incorrect bookings. | Keep the reason limited to the booking purpose, label required fields, and explain validation errors in plain language. The schema requires a reason, but the form and its validation are not implemented. | Documented only |

## CSV exports (T4-03)

All exports go through `export_csv()` in
`src/booking_app/services/analytics_service.py`. It applies the same steps to
every export, so no export can skip a privacy rule:

1. **Role check:** only the Learning Resources Manager may export (BR-07).
   Students and Staff receive a `PermissionError`.
2. **Date-bounded query:** `src/booking_app/analytics_repository.py` reads from
   the `booking_export` and `seminar_analytics_masked` views with parameterised
   SQL. Neither view contains user details.
3. **Column allow-list:** only the columns listed in `EXPORT_COLUMNS` are
   written, in that order. Any other column a query returns is dropped (BR-29).
4. **Small-group suppression:** in grouped exports, every figure for a group
   with fewer than `SMALL_GROUP_THRESHOLD` (5) bookings, including 0, is shown
   as “suppressed”. Group labels such as the course name stay visible (BR-30).

| Export | One row per | Columns | Suppression |
|---|---|---|---|
| `booking_summary` | Booking | booking_date, start_time, end_time, booking_status_text, booking_scope, resource_names | None: rows carry no user details |
| `course_session_demand` | Course per week | course_name, department_name, week_start, total_bookings, booked_count, cancelled_count, attended_count, no_show_count, total_booked_minutes | All figures hidden when total_bookings is under 5 |

**Why `booking_id` and other keys are excluded:** an internal key such as
`booking_id` or `user_id` can be joined back to the bookings or users table to
identify a person, so no column ending in `_id` is exported.

**Tests:** `tests/test_exports.py` was committed before the code, following
test-driven development. It checks that each allow-list has no ID or personal
columns, that each CSV header matches its allow-list exactly, that no CSV text
contains an institutional ID, seeded display name or e-mail address, that zero
and small groups are suppressed, that exports respect the selected period, and
that only the Manager can export.

**Known limitations**

- Complementary suppression is not applied: a total shown elsewhere could let
  a reader work out a hidden group's figure.
- The seed data contains only 15 course bookings, so every row of
  `course_session_demand` is currently suppressed.
- The Streamlit reports page that offers these CSVs as downloads is not yet
  built; it should call `export_csv()` and must not suppress or filter columns
  itself.

## Assumptions

- The 12-month retention period is a proposed prototype policy, not an existing institutional retention requirement; confirm it with the university before use with real data.
- The current source files are the basis for implementation status; requirements and architecture documents describe intended behavior, not proof that it runs.
