BEGIN TRANSACTION;

CREATE TABLE IF NOT EXISTS special_resource_access (
    department_id INTEGER NOT NULL REFERENCES department (department_id),
    user_id INTEGER NOT NULL REFERENCES users (user_id),
    PRIMARY KEY (department_id, user_id)
);

CREATE TRIGGER IF NOT EXISTS special_resource_access_requires_student
BEFORE INSERT ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN users booker ON booker.user_id = booking.user_id
    JOIN users attendee
      ON attendee.user_id = COALESCE(booking.booked_for_user_id, booking.user_id)
    JOIN resources resource ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND booker.user_type = 'Student'
      AND attendee.user_type = 'Student'
      AND EXISTS (
          SELECT 1
          FROM special_resource_access any_access
          WHERE any_access.department_id = resource.department_id
      )
      AND NOT EXISTS (
          SELECT 1
          FROM special_resource_access allowed_access
          WHERE allowed_access.department_id = resource.department_id
            AND allowed_access.user_id = booking.user_id
      )
)
BEGIN
    SELECT RAISE(ABORT, 'special_resource_access_required');
END;

CREATE TRIGGER IF NOT EXISTS special_resource_access_requires_student_update
BEFORE UPDATE OF booking_id, resource_id ON booking_resource
WHEN EXISTS (
    SELECT 1
    FROM bookings booking
    JOIN users booker ON booker.user_id = booking.user_id
    JOIN users attendee
      ON attendee.user_id = COALESCE(booking.booked_for_user_id, booking.user_id)
    JOIN resources resource ON resource.resource_id = NEW.resource_id
    WHERE booking.booking_id = NEW.booking_id
      AND booker.user_type = 'Student'
      AND attendee.user_type = 'Student'
      AND EXISTS (
          SELECT 1
          FROM special_resource_access any_access
          WHERE any_access.department_id = resource.department_id
      )
      AND NOT EXISTS (
          SELECT 1
          FROM special_resource_access allowed_access
          WHERE allowed_access.department_id = resource.department_id
            AND allowed_access.user_id = booking.user_id
      )
)
BEGIN
    SELECT RAISE(ABORT, 'special_resource_access_required');
END;


PRAGMA user_version = 7;
COMMIT;
