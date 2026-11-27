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
| Anonymisation of reports and exports | Small groups or repeated filtered reports can reveal who used a resource. Booking and audit tables contain user-linked keys, and no export implementation currently applies privacy rules. | Never include names, institutional IDs, or user keys in analytics or exports. Suppress every department or course group with fewer than 5 bookings as “suppressed,” not zero; consider complementary suppression so totals or repeated filters cannot reveal a hidden group. | Documented only |
| Fair representation by course and department | If course or department demand is not available, decision-makers may miss where pressure falls or exclude courses from planning. Suppression can also hide legitimate low-volume demand if presented as zero. | Include demand summaries for every course and department in the reporting period, with groups under 5 bookings labelled “suppressed.” The schema has department/course reference tables, but the analytics implementation must ensure no course is silently omitted and explain suppression to readers. | Documented only |
| Accessibility (NFR-06) | Core forms, navigation, and reports may be inaccessible to people who rely on keyboards, labels, or non-colour cues. | Core forms, navigation, and reports shall be usable by keyboard, with programmatic/visible labels and information conveyed by text or symbols as well as colour. | Future work |
| Usability and safe data entry | Free-text reasons and unclear validation may encourage unnecessary disclosure or lead to incorrect bookings. | Keep the reason limited to the booking purpose, label required fields, and explain validation errors in plain language. The schema requires a reason, but the form and its validation are not implemented. | Documented only |

## Assumptions

- The 12-month retention period is a proposed prototype policy, not an existing institutional retention requirement; confirm it with the university before use with real data.
- The current source files are the basis for implementation status; requirements and architecture documents describe intended behavior, not proof that it runs.
