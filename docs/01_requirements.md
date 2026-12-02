# Prototype Requirements Specification

This specification describes the intended Python 3.11+ booking prototype. It is
based on the agreed project definitions and is not an implementation-status
audit.

## Functional requirements

| Group | ID | Requirement | Priority |
|---|---|---|---|
| **Data capture** | FR-01 | Store each booking's student or staff ID, resource type and name, date, start and end time, status, department, course, and reason for booking. | Must |
| | FR-02 | Restrict resource types to Study Room, Computer Lab, Specialist Equipment, Academic Support Session, and Group-work Space, and statuses to Booked, Cancelled, Attended, and No-show. | Must |
| | FR-03 | Enforce configurable opening hours (default 08:00–20:00) and 30-minute booking slots. | Must |
| **Booking CRUD** | FR-04 | Let authorised users create a booking and persist it in SQLite. | Must |
| | FR-05 | Let users with read permission view booking details; students can view only their own bookings. | Must |
| | FR-06 | Let authorised users update permitted booking fields; students can update only their own bookings. | Must |
| | FR-07 | Let students cancel only their own bookings, and let staff cancel any booking. | Must |
| | FR-08 | Let staff delete Cancelled bookings only; students and Learning Resources Managers cannot delete bookings. | Must |
| **Conflict detection** | FR-09 | Reject a new or updated active booking when it overlaps another active booking for the same resource and date, using `new_start < existing_end AND new_end > existing_start`. | Must |
| | FR-10 | Exclude Cancelled bookings from conflicts and allow adjacent bookings; treat Booked, Attended, and No-show as active. | Must |
| **Search and filter** | FR-11 | Allow permitted users to find bookings by date, resource, status, department, course, and booking ID without exposing records outside their access. | Should |
| **Analytics** | FR-12 | Show most frequently booked resources and busiest booking days and times for a selected period. | Must |
| | FR-13 | Show cancelled-booking counts and cancellation rate (cancelled bookings / all bookings) for a selected period. | Must |
| | FR-14 | Calculate per-resource utilisation as active-booking minutes / available opening minutes in the selected period, and identify resources below the configurable 20% threshold as underused. | Must |
| | FR-15 | Show booking trends over time for a selected period. | Should |
| | FR-21 | Flag pressure weeks when weekly active bookings exceed 1.5 times the median weekly active bookings in the selected period. | Should |
| | FR-22 | Show active booking demand by department and course for the selected period, labelling groups with fewer than five bookings “suppressed” rather than showing zero. | Must |
| | FR-24 | Show the no-show rate of past student bookings by resource type, department and course for the selected period, against the overall rate, so the Learning Resources Manager can see where booked resources go unused without identifying individuals. | Should |
| | FR-25 | Show, as two charts, how many students can book each special department's resources, and each special-access resource's active student bookings per listed student for the selected period, showing the real figures for every department however few students are listed. | Should |
| **Special resource access** | FR-23 | Restrict bookings of special resources to students listed for that department. | Must |
| | FR-26 | Let Students request access to unavailable special-resource departments and let Staff and Learning Resources Managers review and approve or deny those requests. | Must |
| **Visualisation** | FR-16 | Present analytics as readable charts and summaries in a Streamlit web app. | Must |
| **Reports and export** | FR-17 | Let Learning Resources Managers view and export booking summaries and analytics for a selected period. | Should |
| | FR-18 | Exclude individual student and staff IDs from analytics and exports, and show department or course groups with fewer than five bookings as “suppressed”, not as zero. | Must |
| **Access control** | FR-19 | Provide a simulated login using seeded users and enforce Student, Staff, and Learning Resources Manager permissions on every booking and analytics operation. | Must |
| | FR-20 | Give Students create/read/update/cancel access only to their own bookings; give Staff create/read/update/cancel access to any booking and delete access to Cancelled bookings only; give Learning Resources Managers read-only access to bookings, analytics, and reports. | Must |

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | **Usability:** The booking form shall clearly label required fields and explain validation errors in terms of what the user must fix. |
| NFR-02 | **Reliability:** The system shall prevent conflicting active bookings, including when bookings are created or updated concurrently, and reject invalid or incomplete data without saving it. |
| NFR-03 | **Privacy:** Store only the booking data needed for the prototype; analytics and exports shall never include individual student or staff IDs, and groups with fewer than five bookings shall be suppressed. |
| NFR-04 | **Maintainability:** Keep the application modular, use parameterised SQL with Python's standard `sqlite3` module (no ORM), and maintain automated pytest coverage for core behavior. |
| NFR-05 | **Performance:** Load and analyse 3,000 bookings in under 2 seconds on a laptop under normal prototype use. |
| NFR-06 | **Accessibility:** Core forms, navigation, and reports shall be usable by keyboard, with programmatic/visible labels and information conveyed by text or symbols as well as colour. |

## Traceability

Scenario requirement 1 = data capture; 2 = analytics; 3 = authorised CRUD;
privacy and usability = the agreed privacy/usability constraints.

| ID | Scenario requirement met |
|---|---|
| FR-01 | 1 |
| FR-02 | 1 |
| FR-03 | 1 |
| FR-04 | 3 |
| FR-05 | 3 |
| FR-06 | 3 |
| FR-07 | 3 |
| FR-08 | 3 |
| FR-09 | 3 |
| FR-10 | 3 |
| FR-11 | 1, 3 |
| FR-12 | 2 |
| FR-13 | 2 |
| FR-14 | 2 |
| FR-15 | 2 |
| FR-16 | 2 |
| FR-17 | 2, privacy and usability |
| FR-18 | 2, privacy and usability |
| FR-19 | 3 |
| FR-20 | 3 |
| FR-21 | 2 |
| FR-22 | 2, privacy and usability |
| FR-23 | 3 |
| FR-24 | 2, privacy and usability |
| FR-25 | 2, privacy and usability |
| FR-26 | 3 |
| NFR-01 | privacy and usability |
| NFR-02 | 1, 3 |
| NFR-03 | privacy and usability |
| NFR-04 | 1, 2, 3 |
| NFR-05 | 2 |
| NFR-06 | privacy and usability |

## Open questions

| Question for the team | Default assumption for the prototype |
|---|---|
| What date range should analytics show by default? | The most recent 30 calendar days, with the user able to choose another period. |
| Which export format should be supported? | CSV for tabular summaries; exports follow the same ID-exclusion and small-group suppression rules as reports. |
| Which timezone and date boundary should bookings use? | Use the university's local time; bookings start and end on the same calendar day. |
| Should students have per-user booking limits or be able to make recurring bookings? | Neither limits nor recurring bookings are included in this prototype. |
| How will users authenticate beyond the demonstration? | Use seeded synthetic users and simulated login; do not connect to a university identity system or use real personal data. |

## Assumptions

- The agreed role permissions, resource types, statuses, conflict rule, opening hours, slot length, utilisation formula and threshold, and privacy suppression threshold are authoritative.
- The default analytics period, CSV export, local-time handling, lack of booking limits/recurrence, and seeded-user login are provisional defaults only, pending the open questions above.
