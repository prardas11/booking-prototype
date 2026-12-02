-- v6 -> v7: add a six-digit booking code to every booking.
-- The transaction is left open on purpose: Database.migrate() backfills a
-- unique code for each existing booking, sets user_version = 7 and commits.
BEGIN TRANSACTION;

ALTER TABLE bookings ADD COLUMN booking_code TEXT CHECK (
    booking_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
);
CREATE UNIQUE INDEX idx_bookings_booking_code ON bookings (booking_code);
