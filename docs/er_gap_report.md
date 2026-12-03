# ER Diagram Gap Report

Compared the table and relation inventory supplied for the ER diagram with
`src/repositories/schema.sql`. The diagram's declared types were read from the
ER block in `docs/03_database_design.md`.

## Tables and columns

- Every supplied diagram table exists in the schema: `locations`,
  `resource_type`, `resources`, `booking_resource`, `bookings`,
  `booking_statuses`, `users`, `course`, `department`, and `session_slot`.
- No columns are missing from the schema for those tables, and no columns in
  those schema tables are omitted from their ER entities.
- `resource_closure` exists in the schema but is absent from the supplied
  diagram table list. Its columns are `closure_id`, `closure_date`,
  `resource_id`, and `reason`; it references `resources` by `resource_id`.
- Schema v9 adds `retention_notice` and `retention_override`, drawn in the Mermaid ER
  block with the `users.is_masked` column. Both are absent from the supplied table list
  used for this comparison. `retention_notice` references `users` by `user_id`.
- The schema also has `audit_log`. It is drawn in the current Mermaid ER block,
  but is omitted from the supplied table and relation lists used for this
  comparison. Its columns are `id`, `actor_user_id`, `action`, `booking_id`,
  `change_summary`, and `changed_at`.

## Type inconsistencies

The following ER declarations differ from the SQLite declarations. The schema
stores all listed date/time values as `TEXT` and validates their formats where
required. SQLite treats `VARCHAR` as text affinity, but `DATE`, `DATETIME`,
`TIMESTAMP`, and `BOOLEAN` are not distinct native storage classes.

| Table | Column | Diagram type | Schema type |
|---|---|---|---|
| `users` | `user_institutional_id` | `VARCHAR(255)` | `TEXT` |
| `users` | `user_display_name` | `VARCHAR(255)` | `TEXT` |
| `users` | `user_email` | `VARCHAR(255)` | `TEXT` |
| `users` | `user_phone` | `VARCHAR(255)` | `TEXT` |
| `users` | `user_type` | `VARCHAR(255)` | `TEXT` |
| `resources` | `name` | `VARCHAR(255)` | `TEXT` |
| `resources` | `weekday_open` | `BOOLEAN` | `INTEGER` |
| `resources` | `weekend_open` | `BOOLEAN` | `INTEGER` |
| `resources` | `open_time` | `DATETIME` | `TEXT` |
| `resources` | `close_time` | `DATETIME` | `TEXT` |
| `bookings` | `booking_date` | `DATE` | `TEXT` |
| `bookings` | `start_time` | `TIMESTAMP` | `TEXT` |
| `bookings` | `end_time` | `TIMESTAMP` | `TEXT` |
| `bookings` | `booking_reason` | `VARCHAR(255)` | `TEXT` |
| `bookings` | `created_at` | `DATETIME` | `TEXT` |
| `bookings` | `updated_at` | `DATETIME` | `TEXT` |
| `bookings` | `cancelled_at` | `DATETIME` | `TEXT` |
| `locations` | `room_num` | `VARCHAR(255)` | `TEXT` |
| `locations` | `step_free_access` | `BOOLEAN` | `INTEGER` |
| `course` | `course_name` | `VARCHAR(255)` | `TEXT` |
| `department` | `department_name` | `VARCHAR(255)` | `TEXT` |
| `resource_type` | `resource_type_name` | `VARCHAR(255)` | `TEXT` |
| `session_slot` | `session_date` | `DATE` | `TEXT` |
| `session_slot` | `start_time` | `DATETIME` | `TEXT` |
| `session_slot` | `end_time` | `TIMESTAMP` | `TEXT` |

Other compared columns have matching declared types.

## Relations

All supplied relations have matching foreign keys in the schema:

- `resources` to `locations`, `resource_type`, and `department`
- `booking_resource` to `bookings` and `resources`
- `bookings` to `users`, `booking_statuses`, `course`, and `session_slot`
- `users` to `department` and `course`
- `course` to `department`
- `session_slot` to `resources`

## Identifiers

No invalid identifiers were found in the current ER block. In particular, the
session date column is written `session_date`; `session-date` would be invalid
as an unquoted SQL identifier and does not appear in the current diagram.
