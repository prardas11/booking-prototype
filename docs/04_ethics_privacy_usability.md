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
| Accessibility (NFR-06) | Core forms, navigation, and reports may be inaccessible to people who rely on keyboards, labels, or non-colour cues. | No chart relies on colour alone (T4-02): bar charts write each value as text, the heatmap writes the count in every cell, underused resources are labelled “▼ underused” and pressure weeks “▲ pressure”. Colours come from a colour-blind-safe palette with separate light and dark steps, and every chart is paired with a table on the page. Keyboard use of the Streamlit forms, navigation and filters has not yet been checked. | Charts done (T4-02); keyboard check pending |
| Usability and safe data entry | Free-text reasons and unclear validation may encourage unnecessary disclosure or lead to incorrect bookings. | Keep the reason limited to the booking purpose, label required fields, and explain validation errors in plain language. The schema requires a reason, but the form and its validation are not implemented. | Documented only |

## CSV exports (T4-03)

The Reports page offers eight CSV exports. All of them come from
`export_tables()` in `src/booking_app/services/analytics_service.py`, so every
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

- The 12-month retention period is a proposed prototype policy, not an existing institutional retention requirement; confirm it with the university before use with real data.
- The current source files are the basis for implementation status; requirements and architecture documents describe intended behavior, not proof that it runs.
