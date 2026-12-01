# Final Assumptions

Learning-Resource Booking Prototype (WM9QF-15)

The scenario names the resource types, the data to collect, the kinds of analytics, and "authorised
users". It does **not** define roles, booking rules, metric formulas or privacy thresholds. The
assumptions below are the decisions the team made to fill those gaps.

Each assumption is stated as **built**, has a short reason, and shows which stakeholder confirms it in the
interview:
- **LRM**: Learning Resources Manager
- **SSR**: Student Services Representative

**Interview ✱** marks the high-impact assumptions. If a stakeholder disagrees with one of these, the data
model or the main metric changes.

---

## 1. Users and access

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A1 | There are three roles: **Student**, **Staff** and **Learning Resources Manager**. No other roles (such as department admin or technician) exist. | These are the minimum roles the brief implies: those who book, those who manage, and those who report. | LRM ✱ |
| A2 | **Students** create, view, change and cancel **only their own** bookings, and cannot delete. | Least privilege, and it protects other students' data. | SSR |
| A3 | **Staff** can view, change and cancel **any** booking in any department. They can book for themselves or **on behalf of a student**, and record attendance. | One operational role keeps the prototype simple. In reality, staff powers may need to be limited to a department. | LRM ✱ |
| A4 | Staff may **delete only bookings that are already Cancelled**. | This keeps the history of real demand. Deletion is for clearing errors, not for hiding usage. | LRM |
| A5 | The **Manager is read-only** for bookings. They cannot create, edit or cancel. | It separates reporting from operations, so the person producing reports does not change the data behind them. | LRM ✱ |
| A6 | **Only the Manager** can see analytics and export reports. | Analytics are a planning tool. Fewer viewers means less privacy risk. | LRM |
| A7 | Login is **simulated**: you choose or type a synthetic ID (`STU`/`STF`/`MGR` + 6 digits) with no password. The ID prefix sets the role. | The brief says the prototype does not need to be production-ready. Real university sign-on (SSO) is out of scope. | LRM |
| A8 | Each user belongs to **one department**. Each student is on **one course**. Staff have no course. | This gives a simple, unambiguous grouping for the department and course reports. | LRM |

## 2. Resources

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A9 | There are exactly **five fixed resource types**: Study Room, Computer Lab, Specialist Equipment, Academic Support Session and Group-work Space. | These are taken directly from the brief and locked in the database so reports stay consistent. | LRM |
| A10 | **Every resource is booked as a whole unit for a time block** by one booking. Capacity is recorded but does not allow shared use of the same resource at the same time. | This gives the simplest correct conflict rule. Per-seat lab booking or equipment loans would need a different model. | LRM / SSR ✱ |
| A11 | **Academic support sessions** can also run as timetabled sessions with a fixed number of places (one place per student, and a course booking takes the whole session). Sessions are created in the database, not through the UI. | Support sessions are group events rather than rooms. | LRM |
| A12 | A resource marked **out of service** or **closed** on a date cannot be booked. Existing bookings are kept and flagged rather than cancelled automatically. | No booking is lost silently. Staff decide what to do. | LRM |
| A13 | The seeded inventory is **12 resources in one building**, all step-free. | This is enough synthetic data to show every resource type and the analytics. | LRM |

## 3. Booking rules

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A14 | All resources are open **08:00–20:00**. The hours can be changed in `config.py`. | These are typical campus teaching hours, and one setting keeps them adjustable. | LRM |
| A15 | Bookings use **30-minute slots** and last **30 minutes to 4 hours**. | Slots are easy to read and compare. The 4-hour cap stops one person holding a space all day. | SSR |
| A16 | Bookings can be made **from today up to 6 calendar months ahead**, and never in the past. | That covers a full semester without allowing long-range hoarding. | LRM / SSR |
| A17 | A **reason is required**: free text, up to 200 characters. | The brief asks for it. The length cap limits how much personal detail can be entered. | LRM |
| A18 | **No per-student limit, no recurring bookings, no approval step, no waiting list.** A valid booking is confirmed immediately. | These are kept out of the prototype on purpose. Fair access is monitored through reports instead of quotas (slide 5: "no hard quota rule yet"). | LRM / SSR ✱ |
| A19 | One booking covers **one resource**. | Matches how the brief lists the data: one resource name per booking. | SSR |
| A20 | Times use **the university's local time**, and a booking starts and ends on the same day. | The prototype covers a single campus. | LRM |

## 4. Statuses, conflicts and attendance

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A21 | The statuses are **Booked, Cancelled, Attended and No-show** only. | They cover the full life of a booking and give data for cancellation and no-show reports. | LRM |
| A22 | Booked, Attended and No-show are **active**: they block the time slot and count as use. Cancelled frees the slot. | A no-show still prevented anyone else from booking. | LRM ✱ |
| A23 | A **clash** is any overlap between two active bookings on the same resource. **Back-to-back bookings are allowed**, with no gap between them. | This is the standard rule for overlapping time intervals. Slide 5 says the team assumed it. | LRM |
| A24 | Clashes are blocked **at two levels**: the form only offers free times, and the database rejects any overlap. This includes two people booking at the same moment. | It meets the reliability priority. | LRM |
| A25 | **Staff record attendance by hand**, on or after the booking date. Cancelled, Attended and No-show are final. | There is no card reader or check-in in the prototype. Final statuses keep reports stable. | LRM ✱ |
| A26 | Students may **cancel at any time**, and a late cancellation counts the same as an early one. | Simplicity. Late cancellations are not reported separately. | LRM |

## 5. Analytics definitions

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A27 | **Utilisation** = booked minutes ÷ opening minutes in the period. It is **based on time, not on seats**. | It can be measured from the booking data and is easy to explain. | LRM ✱ |
| A28 | A resource is **underused** below **20%** utilisation. The threshold can be changed. | A clear, adjustable cut-off for planning. | LRM ✱ |
| A29 | **Overbooked or high-pressure** is shown as **pressure weeks**: weeks with more than **1.5 × the median** weekly active bookings. Failed booking attempts are not recorded. | The system blocks clashes, so a resource can never be literally double-booked. Pressure weeks show peak demand instead. | LRM ✱ |
| A30 | **Cancellation rate** = cancelled ÷ all bookings, overall and per resource type. | Uses the counts directly, with no adjustment. | LRM |
| A31 | **Busiest times** count bookings by the hour they **start**. Weeks start on **Monday**. The default period is the **last 30 days** (with presets for the whole semester and a custom range). | A consistent way to group bookings. Planners usually think in weeks. | LRM |
| A32 | **Department and course demand** use the department and course of the **student or staff member the booking is for**, not the department that owns the resource. | It answers "which students need space", which is the fair-access question the SSR raises. | LRM / SSR ✱ |

## 6. Privacy and reporting

| # | Assumption | Reason | Confirm with |
|---|---|---|---|
| A33 | Analytics and exports **never contain names, IDs, emails or booking reasons**. | Data minimisation. Planning needs patterns, not people. | SSR |
| A34 | Any department or course group with **fewer than 5 bookings** shows as **"suppressed"**, never 0. | Small groups could identify individuals, and showing 0 would hide real demand. | SSR |
| A35 | Reports are **on-screen charts with matching tables**, plus **CSV / ZIP exports**. | Suitable for non-technical readers, and the exports open in Excel. | LRM |
| A36 | All data is **synthetic**: 200 users and 3,000 bookings plus 300 cancellations over a 12-week semester (Sep–Nov 2025). Peaks fall Tue–Thu 13:00–17:00, and two resources are deliberately underused. | No real personal data is used. The patterns are there so every analytic has something to show. | LRM |
| A37 | **Booking records are kept 12 months**, then deleted or anonymised. This is a proposed policy and is not yet automated. | One full year of demand. The real period must be confirmed with the university. | LRM |
| A38 | Every create, update, cancel and delete is written to an **audit log**. The log has no screen in the prototype. | Accountability for changes. | LRM |

---

## Slide-ready version (top 8 for an "Assumptions" slide)

1. **Three roles:** Students manage their own bookings, Staff manage all of them, and the Manager is read-only with reports.
2. **Five fixed resource types**, each booked as a whole unit (not per seat).
3. **Open 08:00–20:00** in 30-minute slots, 30 minutes to 4 hours, up to 6 months ahead.
4. **Active = Booked, Attended or No-show.** Overlaps are rejected; back-to-back bookings are allowed.
5. **Utilisation is booked time ÷ open time.** Underused means below 20%.
6. **"Overbooked" is shown as pressure weeks** (more than 1.5 × the median weekly bookings).
7. **No names or IDs in analytics;** groups under 5 are shown as "suppressed".
8. **Simulated login and synthetic data only.** No quotas, recurring bookings or approvals yet.

---

## Corrections needed in the deck before submission

Checked against `main` @ `c359b44`:

| Slide | Deck says | Code actually does |
|---|---|---|
| 16 | 163 tests, 14 test files | **200 tests**, all passing, in **11 test files** (plus `conftest.py`) |
| 13 | "Students book self, **staff book any**" | Staff book for **themselves or a student** (the picker lists students only) |
| 10 | Staff: "Self, proxy **& course**" | Course bookings are enforced in the database only. **No screen creates them.** |
| 10 | Login: "Seeded selector" | A seeded selector **or** typing an ID |
| 13 | "Update … on **active** bookings" | Rescheduling is allowed only for **Booked**, non-session bookings. Other bookings can only change their reason. |
| 6, 19 | NFR-06 accessibility "not yet built" | **Partly built**: charts carry text values, ▲/▼ labels, a colour-blind-safe palette and a paired table. The keyboard audit is still pending. |
| 8 | "Three-layer architecture" | `docs/02_architecture.md` describes **four** layers (Presentation, Service, Analytics, Data). Pick one wording. |
| 5, 9, 10, 13, 14, 18 | `[Insert tutor actual response]`, screenshot and contribution placeholders | Need filling in |
| 20 | "Support cap mismatch (50 vs 30)" | Confirmed: seeded session slots allow 50 places, but the Academic Support Session type maximum is 30. |
