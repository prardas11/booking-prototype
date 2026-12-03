# Business Rules

These rules define the expected behavior that the pytest suite should verify.
“Manager” in the matrix means the Learning Resources Manager role.

## Permissions

| Rule | Action | Student | Staff | Manager |
|---|---|---|---|---|
| BR-01 | Create | Own bookings only | Any booking | Not allowed |
| BR-02 | Read | Own bookings only | Any booking | Any booking |
| BR-03 | Update | Own bookings only | Any booking | Not allowed |
| BR-04 | Cancel | Own bookings only | Any booking | Not allowed |
| BR-05 | Delete | Not allowed | Cancelled bookings only | Not allowed |
| BR-06 | Run analytics | Not allowed | Not allowed | Allowed |
| BR-07 | Export | Not allowed | Not allowed | Allowed |
| BR-45 | View retention status | Not allowed | Not allowed | Allowed (counts only) |

## Validation

- **BR-08:** A booking can be created only for today or a future date no later than six calendar months ahead.
- **BR-09:** When an existing booking's date is changed, the new date must meet BR-08; changing other fields on a historical booking does not make its date invalid.
- **BR-10:** A booking's start and end times must both fall on a 30-minute boundary (`:00` or `:30`).
- **BR-11:** A booking must start at or after 08:00 and end at or before 20:00, using the configurable opening hours in `config.py`.
- **BR-12:** A booking's end time must be later than its start time on the same date.
- **BR-13:** A booking's duration must be at least 30 minutes and no more than 4 hours.
- **BR-14:** A booking reason must contain non-whitespace text and be no longer than 200 characters after surrounding whitespace is stripped.
- **BR-15:** A Student institutional ID must match `STU` followed by six digits, a Staff ID must match `STF` followed by six digits, and a Manager ID must match `MGR` followed by six digits.

## Status transitions

- **BR-16:** A booking may transition from Booked to Cancelled at any time.
- **BR-17:** A booking may transition from Booked to Attended or No-show only on or after its booking date.
- **BR-18:** A Cancelled booking cannot transition to any other status.
- **BR-19:** An Attended or No-show booking cannot transition to another status.

## Conflicts

- **BR-20:** A create or update that would leave a booking active must be rejected when another active booking for the same resource and date overlaps it under `new_start < existing_end AND new_end > existing_start`. Bookings that share the same session slot are attendees of one session and do not conflict with each other (see BR-31 to BR-34).
- **BR-21:** Booked, Attended, and No-show bookings are active for conflict checks, while Cancelled bookings are excluded.
- **BR-22:** Adjacent bookings do not conflict when one booking ends exactly when the other begins.
- **BR-23:** An update's conflict check must exclude the booking being updated, so a booking does not conflict with itself.

## Session slots

- **BR-31:** A session slot admits up to its `max_attendees` active bookings (Booked, Attended, No-show); one booking is one seat, and Cancelled bookings free their seat. A booking that would exceed the limit is rejected as `slot_full`.
- **BR-32:** A slot-backed booking must use the slot's resource, date, start time and end time exactly; otherwise it is rejected as `slot_mismatch`.
- **BR-33:** A user may hold at most one active booking per slot (`slot_duplicate_attendee`).
- **BR-34:** Slot-backed bookings are still checked against ad-hoc bookings of the same resource under BR-20; only bookings sharing the same slot are exempt from each other.
- **BR-35:** A course booking on a session slot takes the whole slot: it requires the slot to have no other active booking, and blocks all other active bookings while it is active.
- **BR-36:** A booking records who made it (`user_id`) and, optionally, who it is for (`booked_for_user_id`); only Staff may book for someone else. A slot attendee is the person it is for.

## Special resource access

- **BR-37:** A resource is special when its department has at least one row in `special_resource_access`. A Student may create or update a booking on a special resource only when a row exists for that Student's internal `users.user_id` and the resource's `department_id`. This restriction does not block cancellation; existing cancellation permissions still apply. Staff and Learning Resources Managers are not restricted by this table. Read access is unchanged (BR-02). The rule applies to booking creation and updates, and database triggers reject unauthorized Student actions that bypass the service. Resources whose department has no access rows follow existing rules. Each `(department_id, user_id)` pair is unique and both columns are required.

The synthetic demo seed grants access by the Student's department as follows. Each permitted Student receives an individual `(department_id, user_id)` row; the department mapping is only used to generate those rows.

| Resource-owning department | Student departments given access |
|---|---|
| Engineering (Computer Lab resources) | Mathematics, Physics, Engineering, Health and Life Sciences |
| Biology labs (Biology Lab resources) | Health and Life Sciences |
| Business and Management | None |
| Other seeded departments | None |

Biology-related students in this prototype are represented under the existing Health and Life Sciences department; there is no separate Biology department. No access is inferred from course or job role. The demo seed creates individual access rows for students in the listed departments; Business and other unlisted Students have no rows for Engineering or Biology labs resources.

- **BR-38:** A Student without access to a special-resource department may submit one pending access request for that department. Staff and Learning Resources Managers may approve or deny pending requests. Approval adds the Student to `special_resource_access`; denial does not grant access. Students can review their own request statuses, and Staff/Managers can review pending requests. The booking selector shows all resources with their access availability; selecting an unavailable special resource offers an access request instead of the booking form.

## Deletion

- **BR-24:** Only Staff may delete a booking, and the booking must have Cancelled status.

## Audit

- **BR-25:** Every successful create, update, cancel, or delete action must write an audit_log row identifying the actor, action, and affected booking.

## Retention

- **BR-40:** A booking becomes due for retention review 12 months after its booking date. The user it belongs to (and, for a booking made for someone else, the person it is for) is sent a retention notice that their data will be deleted. The notice is simulated: it is recorded with its date, not emailed.
- **BR-41:** If the user agrees, their due booking records are deleted.
- **BR-42:** If the user opts out, their due booking records are kept and irreversibly masked: no institutional ID, display name, email, phone or `user_id` link to a person remains. Department, course, resource, date, time and status are kept so analytics still work.
- **BR-43:** If the user does not reply within 30 days of the notice, the default applies and the records are deleted, as if they had agreed.
- **BR-44:** `audit_log` rows linked to a booking follow that booking's outcome (deleted with it, or masked so `actor_user_id` no longer identifies a person). Audit rows linked to no booking (for example the record of a Staff delete, registrations and failed logins) are deleted once they are 12 months old, whatever the user replied. Retention deletion and masking are system actions that are exempt from BR-05, and they are recorded without personal identifiers.
- **BR-45:** The Learning Resources Manager can see the retention status: counts of people due, open notices by reply, notices ready to process, and settled bookings deleted or masked. It shows no names, IDs or booking details, and is read-only. Students and Staff cannot see it, and no role can start a run from the app.

Implementation notes for BR-40 to BR-44:

- "Their records" means the bookings made for the person (the attendee, BR-36). Their account is not deleted.
- Masking replaces the booker, the attendee and every audit actor on the booking with fresh placeholder accounts (`users.is_masked = 1`, role, department and course kept, ID in a reserved `…9xxxxx` range). Each booking gets its own placeholders, so masked bookings cannot be linked to each other or back to a person. The reason becomes "Masked".
- Deleting removes the booking, its resource row and its audit rows. This needs an override of the Cancelled-only delete trigger (BR-05), held in `retention_override` for the length of one transaction.
- A settled notice keeps its dates, reply, outcome and booking count but no `user_id`.
- Seeded data from 2025 is already past 12 months, so a run would notify every seeded user and delete all bookings 30 days later.

## Analytics and privacy

- **BR-26:** The utilisation rate for a resource and period is the minutes of its active bookings divided by its available opening minutes in that period.
- **BR-27:** A resource is underused when its utilisation is below the configurable 20% threshold for the chosen period.
- **BR-28:** The cancellation rate for a period is the number of cancelled bookings divided by all bookings in that period.
- **BR-29:** Analytics and exports must never show an individual Student or Staff institutional ID or display name.
- **BR-30:** A department or course group with fewer than five bookings must be displayed as “suppressed,” never as zero.
- **BR-38:** The no-show rate for a group and period covers student bookings only (the attendee is a Student, whether they booked it or Staff booked it for them). It is the number of No-show bookings divided by the past bookings with attendance recorded (Attended or No-show). Past bookings still marked Booked count as “not recorded” and are left out of the rate. A resource type, department or course with fewer than five recorded bookings, including none, shows “suppressed” in every figure.
- **BR-39:** Demand for a special-access resource (BR-37) in a period is its active bookings attended by Students divided by the number of Students listed for its department. Staff bookings are left out, and a department with no listed Students has 0 bookings per student. Unlike BR-30 and BR-38, these figures are shown for every department, however few Students are listed.

## Design rationale

- The permissions matrix applies least privilege: Students are limited to their own bookings, Staff handle operational changes, and the Learning Resources Manager can inspect reports without changing records.
- Validation keeps bookings schedulable within a consistent timetable; the role-specific ID prefixes let tests distinguish synthetic Student, Staff, and Manager accounts without using real personal data.
- Restricting deletion to Cancelled bookings preserves active reservations and historical demand; audit rows make successful changes traceable even when a booking is deleted.
- The strict overlap comparison permits back-to-back use of a resource, and excluding the updated booking prevents a false self-conflict.
- Utilisation and cancellation formulas follow the agreed definitions, while identifier exclusion and small-group suppression reduce disclosure risk in reports.
- No-shows are reported by group rather than by student: the Manager can see where booked resources go unused and act on it (reminders, booking limits, releasing unclaimed bookings) without singling out individuals. Unrecorded attendance is kept out of the rate so that missing records are not mistaken for misuse.
- Special-access demand is shown per listed student, so a resource open to a few students is compared fairly with one open to many; the list size is shown as a count only, never as names. Small lists are deliberately not suppressed, so the Manager can see every special department; the privacy review records this as an accepted risk.

## Assumptions

- “Six months ahead” means six calendar months after today; if that date does not exist in the target month, use that month's last calendar day.
- The institutional ID patterns are `STU` plus six digits for Students, `STF` plus six digits for Staff, and `MGR` plus six digits for Managers; IDs in the prototype are synthetic.
- Manager export permission follows the Manager's agreed read-only access to reports; Students and Staff do not run analytics or export reports.
- Staff deletion is limited to Cancelled bookings, as confirmed for this rule set, overriding the broader “any booking” permission in the earlier requirements.
- A successful delete retains an audit_log row for the deleted booking, even if the database represents its booking reference as nullable after deletion.
- Whether Staff and Learning Resources Managers should also need explicit access rows for special resources is an open question; the current rule leaves them unrestricted.
