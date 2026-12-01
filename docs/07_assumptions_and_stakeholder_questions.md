# Assumptions Register and Stakeholder Interview Questions

**Purpose.** The brief gives only a short scenario. Everything else in the prototype (roles, room types,
hours, rules, formulas, privacy thresholds) is a decision **the team made on the stakeholders' behalf**.
This document lists each of those decisions, shows where it lives in the code, and gives the question to
put to the stakeholder in the mock interview so we can confirm it or change it.

Snapshot: `main` @ `c359b44`.

### How to read the tables

| Column | Meaning |
|---|---|
| **ID** | `A-xx` assumption reference, to use in interview notes and the report |
| **Source** | Where the assumption comes from: **Brief** = stated in the scenario; **Inferred** = reasonable reading of the brief; **Team** = invented by us with no basis in the brief |
| **Where** | File or rule that hard-codes it |
| **Risk if wrong** | H / M / L: how much rework if the stakeholder disagrees |
| **Ask** | The question for the interview |
| **Who** | LRM = Learning Resources Manager; S2 = the second stakeholder (the brief is cut off after the first; likely a student or academic-staff representative) |

---

## 1. What the brief actually says, and what it does not

| Brief says | Brief does **not** say (so we assumed) |
|---|---|
| Resources: study rooms, computer labs, specialist equipment, academic support sessions, group-work spaces | That these five are the *only* types, and that each is booked the same way |
| Data: student or staff ID, resource type and name, date, time, status, department, course, reason | Which statuses exist; whether "time" means a start and end; whose department (the user's or the resource's) |
| Analytics: most booked, busiest days and times, cancellations, underused, trends | How "underused" or "busiest" is calculated; thresholds; default period |
| "**Authorised** users" can create, read, update and delete | Who the users are, what each role may do, and how they sign in |
| LRM wants: demand reports, **underused or overbooked**, conflict detection, planning summaries, reports for non-technical staff | What "overbooked" means; what format "clear reports" should take |
| Python, relational DB, simple analysis and visualisation | Streamlit, SQLite and pandas were our choices |

---

## 2. Users, roles and access (highest risk)

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-01 | There are exactly **three roles**: Student, Staff, Learning Resources Manager. | Team | `models.Role`, `users.user_type` CHECK | H | "Who will use the system? Are there other roles, such as department admins, technicians who own equipment, academic support tutors, or reception or library desk staff?" | LRM |
| A-02 | **Students** may create, see, change and cancel **only their own** bookings. | Inferred | `auth.can_read/can_update`, BR-01–04 | M | "Should students see when a room is booked, without seeing by whom? Should they see bookings their group-mates made for a shared group space?" | S2 |
| A-03 | **"Staff" is one undifferentiated role** that can see, change and cancel **every** booking in every department. | Team | `auth.can_read_all`, `can_update` | H | "Should a lecturer in Engineering be able to cancel a History student's booking? Should staff powers be limited to their own department or the resources they manage?" | LRM |
| A-04 | Staff can book **on behalf of students only** (the picker lists students), not for other staff. | Team | `pages/bookings.py` "Book for" | L | "Do staff ever book for colleagues, or for a whole class?" | LRM / S2 |
| A-05 | The **Manager is read-only.** They cannot create, change or cancel bookings. | Team | BR-01, `auth.can_create` | M | "Do you, as manager, need to make or override bookings yourself, for example to block a room for maintenance or an event?" | LRM |
| A-06 | **Only the Manager** sees analytics and exports. Staff cannot. | Team | BR-06/07 | M | "Should department leads or staff see analytics for their own area?" | LRM |
| A-07 | **Only Staff may delete**, and only bookings already **Cancelled**. Students never delete. | Team | BR-05, BR-24, trigger `bookings_delete_requires_cancelled` | M | "Do you need to keep cancelled records for reporting, or should staff be able to remove them? How long should records be kept?" | LRM |
| A-08 | **No real login.** You choose or type a synthetic ID (`STU/STF/MGR` + 6 digits) with no password. | Team | `auth.authenticate`, FR-19 | L for a prototype | "In a real system, would this connect to university single sign-on? Is a simulated login acceptable for the prototype?" | LRM |
| A-09 | ID format `STU######`, `STF######`, `MGR######`, and the prefix decides the role. | Team | BR-15, `users` CHECK | L | "What does a real student or staff ID look like? Can one person be both a student and staff, such as a PhD student who teaches?" | LRM |
| A-10 | One user belongs to **one department** and, for students, **one course**. | Team | `users.department_id`, `course_id` | M | "Can students be on joint or multiple courses? Should staff be linked to a course?" | LRM |

---

## 3. Resources and resource types

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-11 | The resource types are **exactly five, fixed** in a database CHECK constraint. | Brief (list) + Team (fixed) | `resource_type` CHECK, FR-02 | M | "Is this the complete list? Will new types be added, such as lecture theatres, quiet pods or loan laptops? Should the manager be able to add types without a developer?" | LRM |
| A-12 | **Every type is booked the same way**: one person takes the whole resource for a time block. | Team | `booking_service.create_booking`, `booking_resource.quantity = 1` | **H** | "Is a computer lab booked as a whole room or seat by seat? Is equipment loaned out (collected and returned) or used in place? Is an academic support session a 1-to-1 appointment or a group class?" | LRM / S2 |
| A-13 | **Capacity is shown but not used**: a 24-seat lab booked by one student is fully taken. | Team | `pages/bookings.py` label, utilisation calculation | **H** | "If one student books a 24-seat lab, can others still use the remaining seats? Should a group booking record how many people attend?" | LRM |
| A-14 | Maximum capacity per type: Study Room 12, Computer Lab 40, Equipment 6, Support Session 30, Group Space 20. | Team | `db._RESOURCE_TYPES`, trigger `resources_capacity_within_type_*` | L | "Are there real size limits per type we should use?" | LRM |
| A-15 | **Seeded inventory** of 12 resources (3 rooms, 3 labs, 2 equipment, 2 support sessions, 2 group spaces), all in "Main Library" and all step-free. | Team | `seed.RESOURCES` | L | "Roughly how many of each resource are there, and across how many buildings? Is accessibility, such as step-free access, something students need to filter by?" | LRM / S2 |
| A-16 | Each resource "belongs" to a department, but **this is not used** for permissions or reports. | Team | `resources.department_id` | M | "Who owns each resource: a department, or the central learning resources team? Should reports be split by owning department?" | LRM |
| A-17 | **Session slots** (timetabled group sessions with seats, 09:00 and 13:00, 50 places) exist in the database but **cannot be created from the UI**. | Team | `session_slot`, BR-31–35 | M | "Are academic support sessions scheduled in advance by staff, with students signing up for places? Who creates them?" | LRM / S2 |
| A-18 | A **course booking** on a session slot takes the whole slot exclusively. | Team | BR-35 | L | "When a lecturer books a session for a whole course, should individual students still be able to join?" | LRM |
| A-19 | **Closures** (a resource, or everything, closed on a date) exist in the database but have **no UI**. | Team | `resource_closure` | M | "How are closures, maintenance and bank holidays handled today? Who records them?" | LRM |
| A-20 | A resource marked inactive blocks new bookings, but **existing future bookings stay** and appear in a "needs attention" view that is not shown anywhere. | Team | `bookings_needing_attention` view | M | "If a room goes out of service, what should happen to existing bookings: auto-cancel, notify, or move?" | LRM |

---

## 4. Booking rules and time

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-21 | Opening hours are **08:00–20:00 for every resource**, every day. | Team | `config.OPENING_TIME/CLOSING_TIME`, BR-11 | M | "What are the real opening hours? Do labs, the library and support sessions differ? Are there evening or 24-hour spaces?" | LRM |
| A-22 | Seeded resources are **open at weekends** too (`weekend_open = 1`). | Team | `seed.py` | L | "Are resources available at weekends? Which ones?" | LRM |
| A-23 | Bookings use **30-minute slots**. | Team | `config.SLOT_MINUTES`, BR-10 | L | "Is half an hour the right granularity, or do you think in hours or teaching periods?" | S2 |
| A-24 | A booking lasts **30 minutes to 4 hours**. | Team | `MIN/MAX_BOOKING_MINUTES`, BR-13 | M | "Is there a maximum length? Should it differ by type, for example 2 hours for equipment and all day for a lab?" | LRM |
| A-25 | Bookings can be made **from today up to 6 months ahead**. | Team | BR-08 | M | "How far ahead should students and staff be able to book? Should staff get a longer window?" | LRM / S2 |
| A-26 | **No limit** on how many bookings a student can hold, and no fair-use quota. | Team | (none) | M | "Should students be limited, for example to a number of hours per week, to stop room hoarding?" | LRM |
| A-27 | **No recurring bookings** (for example, every Tuesday for 10 weeks). | Team | FR open questions | M | "Do staff or societies need weekly repeating bookings?" | LRM / S2 |
| A-28 | **No approval step.** A valid booking is confirmed immediately. The schema has `approved_by` and an `APPROVE` action, but they are unused. | Team | `bookings.approved_by` | M | "Do any resources, such as specialist equipment, need staff approval before a booking is confirmed?" | LRM |
| A-29 | A **reason is mandatory**, as free text up to 200 characters. | Brief (field) + Team (mandatory, free text) | BR-14 | M | "Is the reason used for anything? Would a dropdown (study, group project, exam prep…) be more useful for reports, and safer for privacy, than free text?" | LRM |
| A-30 | One booking covers **one resource**, even though the database supports several resources and a quantity per booking. | Team | `repositories.insert_booking` | M | "Do people book a room *plus* equipment together?" | S2 |
| A-31 | Bookings **cannot span midnight**, and times use the **server's local time** with no time zone. | Team | `schema.sql` `datetime('now','localtime')` | L | "Is the university on a single campus or time zone?" | LRM |
| A-32 | **Session seats cannot be rescheduled.** You cancel and rebook instead. | Team | `booking_service.update_booking` | L | (Internal; confirm only if asked.) | |
| A-33 | **No notifications** (email or reminders) for booking, cancellation or no-show. | Team | (none) | M | "Should users get confirmations or reminders? Would reminders reduce no-shows?" | S2 |

---

## 5. Statuses, conflicts and attendance

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-34 | The statuses are **Booked, Cancelled, Attended, No-show** and nothing else. | Team | `booking_statuses` CHECK, FR-02 | M | "What statuses do you track today? Do you need Pending, Rejected or Waitlisted?" | LRM |
| A-35 | **Attendance is recorded manually by Staff**, on or after the booking date. | Team | BR-17, `auth.can_record_attendance` | **H** | "How would anyone know whether a student turned up: check-in at a desk, QR code, or swipe card? Who records it? If no one does, is no-show data worth collecting?" | LRM |
| A-36 | Cancelled, Attended and No-show are **final** and cannot be undone. | Team | BR-18/19, trigger `bookings_status_transition` | L | "If staff mark the wrong attendance, should they be able to correct it?" | LRM |
| A-37 | A **conflict** is any overlap of active bookings on the same resource, and back-to-back bookings are allowed. | Inferred | BR-20–22 | L | "Do you need a buffer between bookings for cleaning or setup?" | LRM |
| A-38 | **No-show still counts as "active"**: it blocks the slot and counts towards utilisation. | Team | `ACTIVE_STATUSES` | M | "If someone books but doesn't turn up, should that count as the room being used in your reports?" | LRM |
| A-39 | Students can **cancel at any time**, even minutes before the booking, and all cancellations are counted equally. | Team | BR-16 | M | "Do you care about *late* cancellations? Should there be a cut-off, or should late cancellations be reported separately?" | LRM |
| A-40 | **No waiting list** when a resource is taken. | Team | (none) | L | "When a room is full, should students be able to join a waiting list?" | S2 |

---

## 6. Analytics definitions

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-41 | **Utilisation** = booked minutes ÷ opening minutes. It is time-based and **ignores capacity** (see A-13). | Team | BR-26, `analytics.resource_utilisation` | **H** | "When you say a room is 'well used', do you mean it is booked most of the day, or that its seats are full?" | LRM |
| A-42 | **Underused** = utilisation **below 20%** in the chosen period. | Team | `config.UNDERUSED_THRESHOLD`, BR-27 | M | "What level of use would make you consider a resource underused? Should it differ by type?" | LRM |
| A-43 | **"Overbooked" is not implemented.** The closest feature is "pressure weeks" (more than 1.5 × the median weekly bookings). | Team | FR-21, `analytics.pressure_weeks` | **H** | "What does 'overbooked' mean to you: fully booked at peak times, rejected booking attempts, or more demand than capacity? What would you do with that information?" | LRM |
| A-44 | **Failed or rejected booking attempts are not recorded**, so unmet demand is invisible. | Team | (none) | M | "Would it help to know how often students tried to book and found nothing free?" | LRM |
| A-45 | **Cancellation rate** = cancelled ÷ all bookings, overall and per resource type. | Team | BR-28 | L | "Do you want cancellation rates per resource, per department, or per student?" (Per student conflicts with privacy; see A-50.) | LRM |
| A-46 | "Busiest times" groups bookings by the **hour they start**, not by every hour they occupy. | Team | `analytics.busiest_hours` | L | "Is 'busiest' about when bookings start, or how many rooms are occupied at each hour?" | LRM |
| A-47 | Weeks start on **Monday**. The default analytics period is the **last 30 days**. | Team | `config.DEFAULT_ANALYTICS_DAYS` | L | "Do you plan by term, semester, teaching week or academic year? What period do you usually report on?" | LRM |
| A-48 | **Department and course in reports** come from the **attendee** (the person the booking is for), not from the resource's department. | Team | `repositories.fetch_analytics_rows` | M | "In 'demand by department', do you mean which department's students are booking, or which department's rooms are being booked?" | LRM |
| A-49 | Staff bookings have **no course** and appear as "Not linked to a course". | Team | `analytics.NO_COURSE_LABEL` | L | "Should staff bookings be included in course demand, or reported separately?" | LRM |

---

## 7. Privacy, reporting and data handling

| ID | Assumption | Source | Where | Risk | Ask | Who |
|---|---|---|---|---|---|---|
| A-50 | Analytics and exports **never show individual IDs or names**. | Team (ethics) | BR-29, `EXPORT_COLUMNS` | M | "Do you ever need to see an individual's booking history, for example for repeated no-shows? If so, who may see it and why?" | LRM |
| A-51 | Groups with **fewer than 5 bookings** are shown as **"suppressed"**. | Team | `config.SUPPRESSION_THRESHOLD`, BR-30 | L | "Is a threshold of 5 acceptable for your data protection office? Will 'suppressed' confuse non-technical readers?" | LRM |
| A-52 | Exports are **CSV** (single tables or a ZIP). Charts are on-screen only. | Team | `pages/reports.py` | M | "Who reads these reports, and in what form: Excel, PDF, slides, or a dashboard link? Do you need charts in the export?" | LRM |
| A-53 | "Clear reports for non-technical staff" means **charts plus tables with plain labels**. | Inferred | `pages/analytics.py` | M | "Could you show us a report you use today? What decisions do you make from it?" | LRM |
| A-54 | Data is kept **12 months**, then deleted or anonymised. This is **documented only**, not built. | Team | `docs/04` | L | "How long must booking records be kept? Is there a university retention policy?" | LRM |
| A-55 | Email and phone are stored on the user record; email is never shown, and phone is never filled. | Team | `users.user_email/user_phone` | L | "Do you need to contact users from the system? If not, we will drop these fields (data minimisation)." | LRM |
| A-56 | The **audit log** records every change, but **nobody can view it** in the UI. | Team | `audit_log` | L | "Do you need to see who changed or cancelled a booking, for example after a dispute?" | LRM |
| A-57 | Only **synthetic data** is used: one fixed 12-week semester (Sep–Nov 2025) with 3,000 bookings, peaks Tue–Thu 13:00–17:00, and two resources deliberately underused. | Team | `seed.py` | L | "Do these patterns match what you see? Are there real peaks, such as exam weeks or deadlines, we should model?" | LRM |

---

## 8. Technical choices to justify, not ask about

These are ours to defend in the assessment, not to put to the stakeholder.

| ID | Choice | Justification |
|---|---|---|
| T-01 | Python + Streamlit | The brief asks for Python. Streamlit gives a fast web UI for a prototype. |
| T-02 | SQLite + `sqlite3`, no ORM | Relational, zero setup, and the brief allows a prototype. Parameterised SQL is safe. |
| T-03 | Rules enforced in **both** Python and database triggers | Reliability (NFR-02): no clashes even with concurrent users or other clients. |
| T-04 | pandas + matplotlib | "Simple data analysis and visualisation" from the brief. |
| T-05 | pytest, 200 tests | Supports the reliability and accurate-reporting emphasis. |

---

## 9. LRM's stated needs vs current coverage

| LRM needs | Status | Linked assumptions |
|---|---|---|
| Reports on room and equipment demand | ✅ Frequency, busiest days and times, heatmap, department and course demand | A-46, A-48 |
| Identify **underused** resources | ✅ Below 20% utilisation | A-41, A-42 |
| Identify **overbooked** resources | ⚠️ **Not covered**: only pressure weeks | A-43, A-44 |
| Booking conflict detection | ✅ Blocked at form and database level; free times only | A-37 |
| Summaries for future planning | ⚠️ Partial: weekly trends, no forecasting or term comparison | A-47 |
| Clear reports for non-technical staff | ⚠️ Partial: on-screen charts plus CSV, no PDF or plain-language summary | A-52, A-53 |
| Usability | ✅ Plain error messages, only free times offered; keyboard check still pending | |
| Reliability | ✅ Triggers, transactions, tests | |
| Accurate reporting | ⚠️ Depends on definitions the LRM has not confirmed | A-13, A-35, A-38, A-41 |

---

## 10. Interview plan (priority order)

Ask the **high-risk** questions first. Each one, if answered differently, changes the data model or the
headline metric.

1. **How each resource type is booked** (A-12, A-13): whole room or per seat; loan vs in-place equipment; 1-to-1 vs group support sessions.
2. **What "underused" and "overbooked" mean to you** (A-41, A-42, A-43, A-44), and what decision each report drives.
3. **What staff may do** (A-03, A-05, A-06): limited to their own department? Can the manager book or override?
4. **How attendance is known** (A-35, A-38): is no-show data realistic?
5. **Opening hours, length and advance window** (A-21, A-24, A-25), and whether they vary by type.
6. **Limits, recurrence and approval** (A-26, A-27, A-28).
7. **Report audience and format** (A-52, A-53): "Could you show us a report you use today?"
8. **Privacy** (A-50, A-51, A-54): individual histories, suppression threshold, retention.
9. **Reason field** (A-29): free text vs categories.
10. **Closures and out-of-service handling** (A-19, A-20).

**Suggested opener.** "We've built a first prototype based on some assumptions. We'd like to check the ones that
matter most to you, and show you how each one appears in the system."

**After the interview:** record each answer against its `A-xx` ID, move confirmed items into
`docs/01_requirements.md` / `docs/05_business_rules.md`, and turn changed items into tickets.
