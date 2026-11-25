BEGIN TRANSACTION;

INSERT INTO department (department_id, department_name) VALUES
    (1, 'Computer Science'),
    (2, 'Engineering'),
    (3, 'Business'),
    (4, 'Library Services');

INSERT INTO course (course_id, course_name, department_id) VALUES
    (1, 'BSc Computer Science', 1),
    (2, 'MSc Data Science', 1),
    (3, 'BEng Mechanical Engineering', 2),
    (4, 'MBA', 3);

INSERT INTO resource_type (resource_type_id, resource_type_name, resource_max_capacity) VALUES
    (1, 'Study Room', 12),
    (2, 'Computer Lab', 40),
    (3, 'Specialist Equipment', 6),
    (4, 'Academic Support Session', 30),
    (5, 'Group-work Space', 20);

INSERT INTO booking_statuses (booking_status_id, booking_status_text) VALUES
    (1, 'Booked'),
    (2, 'Cancelled'),
    (3, 'Attended'),
    (4, 'No-show');

COMMIT;
