import csv
from datetime import datetime, timedelta

import pytest

from booking_app import repositories
from booking_app.models import BookingInput, WarwickPerson, WarwickStudent
from booking_app.seed import (
    generate_warwick_people_csv,
    generate_warwick_students_csv,
    load_warwick_people,
    load_warwick_students,
)
from booking_app.services import booking_service
from booking_app.services import registration_service

_STUDENT_ID = "1234567"
_EMAIL = "alex.sample.1234567@warwick.ac.uk"
_PASSWORD = "Correct-Horse-Battery-72!"


@pytest.fixture
def current_student(app_db):
    student = WarwickStudent(
        student_id=_STUDENT_ID,
        email=_EMAIL,
        first_name="Alex",
        last_name="Sample",
        department_code="ENGR",
        course_code="ENGR01",
        year_of_study=2,
        enrolment_status="current",
        department_id=1,
        course_id=1,
    )
    repositories.insert_warwick_students(app_db, [student])
    repositories.insert_warwick_people(
        app_db,
        [
            WarwickPerson(
                institutional_id=student.student_id,
                email=student.email,
                first_name=student.first_name,
                last_name=student.last_name,
                role="Student",
                department_code=student.department_code,
                course_code=student.course_code,
                active=True,
                department_id=student.department_id,
                course_id=student.course_id,
            )
        ],
    )
    app_db.commit()
    return student


def test_fr_reg_01_current_warwick_student_can_register_and_authenticate(
    app_db, current_student
):
    user = registration_service.register_student(
        app_db,
        _STUDENT_ID,
        _EMAIL.upper(),
        _PASSWORD,
    )

    row = app_db.execute(
        "SELECT password_hash, student_id FROM users WHERE user_id = ?",
        (user.user_id,),
    ).fetchone()
    assert user.institutional_id == _STUDENT_ID
    assert row["student_id"] == _STUDENT_ID
    assert row["password_hash"] != _PASSWORD
    assert row["password_hash"].startswith("scrypt$n=16384,r=8,p=1$")
    assert registration_service.authenticate(app_db, _STUDENT_ID, _PASSWORD) == user
    assert registration_service.authenticate(app_db, _STUDENT_ID, "wrong-password") is None


def test_fr_reg_02_non_warwick_email_is_rejected(app_db, current_student):
    with pytest.raises(registration_service.RegistrationError, match="@warwick.ac.uk"):
        registration_service.register_student(
            app_db,
            _STUDENT_ID,
            "alex.sample@example.com",
            _PASSWORD,
        )


def test_fr_reg_03_student_id_not_on_roster_is_rejected(app_db):
    with pytest.raises(registration_service.RegistrationError, match="not on the current"):
        registration_service.register_student(
            app_db,
            "7654321",
            "unknown.person@warwick.ac.uk",
            _PASSWORD,
        )


def test_fr_reg_04_inactive_student_is_rejected(app_db):
    student = WarwickStudent(
        student_id="1234568",
        email="inactive.student@warwick.ac.uk",
        first_name="Inactive",
        last_name="Student",
        department_code="ENGR",
        course_code="ENGR01",
        year_of_study=2,
        enrolment_status="inactive",
        department_id=1,
        course_id=1,
    )
    repositories.insert_warwick_students(app_db, [student])
    repositories.insert_warwick_people(
        app_db,
        [
            WarwickPerson(
                institutional_id=student.student_id,
                email=student.email,
                first_name=student.first_name,
                last_name=student.last_name,
                role="Student",
                department_code=student.department_code,
                course_code=student.course_code,
                active=False,
                department_id=student.department_id,
                course_id=student.course_id,
            )
        ],
    )
    app_db.commit()

    with pytest.raises(registration_service.RegistrationError, match="not currently active"):
        registration_service.register_student(
            app_db,
            student.student_id,
            student.email,
            _PASSWORD,
        )


def test_fr_reg_05_email_must_match_student_record(app_db, current_student):
    with pytest.raises(registration_service.RegistrationError, match="does not match"):
        registration_service.register_student(
            app_db,
            _STUDENT_ID,
            "different.person@warwick.ac.uk",
            _PASSWORD,
        )


def test_fr_reg_06_student_id_can_only_register_once(app_db, current_student):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)

    with pytest.raises(registration_service.RegistrationError, match="already exists"):
        registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)


def test_fr_reg_07_password_length_and_email_local_part_are_checked(
    app_db, current_student
):
    with pytest.raises(registration_service.RegistrationError, match="at least 12"):
        registration_service.register_student(
            app_db,
            _STUDENT_ID,
            _EMAIL,
            "short",
        )
    with pytest.raises(registration_service.RegistrationError, match="must not contain"):
        registration_service.register_student(
            app_db,
            _STUDENT_ID,
            _EMAIL,
            "alex.sample.1234567-Secure!",
        )


def test_fr_reg_08_five_failed_attempts_lock_for_five_minutes(
    app_db, current_student
):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)
    now = datetime(2026, 11, 30, 12, 0)

    for _ in range(5):
        assert registration_service.authenticate(
            app_db, _STUDENT_ID, "incorrect-password", now=now
        ) is None

    attempt = repositories.fetch_login_attempt(app_db, _STUDENT_ID)
    assert attempt is not None
    assert attempt[0] == 5
    assert datetime.fromisoformat(attempt[1]) == now + timedelta(minutes=5)
    assert registration_service.authenticate(
        app_db, _STUDENT_ID, _PASSWORD, now=now + timedelta(minutes=4)
    ) is None
    assert registration_service.authenticate(
        app_db, _STUDENT_ID, _PASSWORD, now=now + timedelta(minutes=5)
    ) is not None
    assert repositories.fetch_login_attempt(app_db, _STUDENT_ID) is None


def test_fr_reg_09_auth_audit_has_no_password_or_hash(app_db, current_student):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)
    registration_service.authenticate(app_db, _STUDENT_ID, "incorrect-password")
    rows = repositories.fetch_audit_rows(app_db)
    actions = [row["action"] for row in rows]

    assert actions == ["REGISTER", "LOGIN_FAILED"]
    assert all(_PASSWORD not in str(tuple(row)) for row in rows)
    assert all("scrypt$" not in str(tuple(row)) for row in rows)
    assert rows[0]["actor_user_id"] is not None
    assert rows[1]["actor_user_id"] is None


def test_fr_reg_10_dataset_loader_maps_codes_to_existing_app_records(
    app_db, tmp_path
):
    path = tmp_path / "synthetic.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=(
                "student_id",
                "email",
                "first_name",
                "last_name",
                "department_code",
                "course_code",
                "year_of_study",
                "enrolment_status",
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                "student_id": _STUDENT_ID,
                "email": _EMAIL,
                "first_name": "Alex",
                "last_name": "Sample",
                "department_code": "ENGR",
                "course_code": "ENGR01",
                "year_of_study": 2,
                "enrolment_status": "current",
            }
        )

    assert load_warwick_students(app_db, path) == 1
    student = repositories.fetch_warwick_student(app_db, _STUDENT_ID)
    assert student is not None
    assert student.department_id == 1
    assert student.course_id == 1
    assert student.email.endswith("@warwick.ac.uk")


def test_fr_reg_11_registered_student_can_sign_in_and_book(
    app_db, current_student, future_weekday
):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)
    user = registration_service.authenticate(app_db, _STUDENT_ID, _PASSWORD)
    assert user is not None

    booking = booking_service.create_booking(
        app_db,
        user,
        BookingInput(
            resource_id=1,
            booking_date=future_weekday,
            start_time="10:00",
            end_time="11:00",
            reason="Revision",
        ),
    )
    assert booking.user_id == user.user_id
    assert booking.status == "Booked"


def test_fr_reg_12_synthetic_dataset_generation_is_repeatable(tmp_path):
    first = generate_warwick_students_csv(tmp_path / "first.csv", count=5)
    second = generate_warwick_students_csv(tmp_path / "second.csv", count=5)

    assert first.read_bytes() == second.read_bytes()


def test_fr_reg_13_login_failures_share_a_generic_message(app_db, current_student):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)

    assert registration_service.authenticate(app_db, _STUDENT_ID, "wrong-password") is None
    assert registration_service.authenticate(app_db, "7654321", "wrong-password") is None
    assert registration_service.invalid_login_message() == (
        "Invalid university ID, email or password"
    )


def test_fr_reg_14_registered_warwick_accounts_are_not_demo_accounts(
    app_db, current_student
):
    registration_service.register_student(app_db, _STUDENT_ID, _EMAIL, _PASSWORD)

    assert all(
        user.institutional_id != _STUDENT_ID
        for user in repositories.fetch_demo_users(app_db)
    )


@pytest.mark.parametrize(
    ("institutional_id", "email", "role"),
    [
        ("2234567", "staff.sample@warwick.ac.uk", "Staff"),
        ("3234567", "manager.sample@warwick.ac.uk", "Manager"),
    ],
)
def test_fr_reg_15_staff_and_managers_get_role_from_directory(
    app_db, institutional_id, email, role
):
    person = WarwickPerson(
        institutional_id=institutional_id,
        email=email,
        first_name="Directory",
        last_name=role,
        role=role,
        department_code="ENGR",
        course_code=None,
        active=True,
        department_id=1,
        course_id=None,
    )
    repositories.insert_warwick_people(app_db, [person])
    app_db.commit()

    user = registration_service.register_account(
        app_db, institutional_id, email, _PASSWORD
    )

    assert user.role == role
    assert user.institutional_id == institutional_id
    assert registration_service.authenticate(app_db, institutional_id, _PASSWORD) == user
    assert all(
        demo_user.user_id != user.user_id
        for demo_user in repositories.fetch_demo_users(app_db)
    )


def test_fr_reg_16_directory_loader_supports_staff_and_manager_rows(app_db, tmp_path):
    path = tmp_path / "warwick_people.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=(
                "institutional_id",
                "email",
                "first_name",
                "last_name",
                "role",
                "department_code",
                "course_code",
                "active",
            ),
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "institutional_id": "2234567",
                    "email": "staff.person@warwick.ac.uk",
                    "first_name": "Staff",
                    "last_name": "Person",
                    "role": "Staff",
                    "department_code": "ENGR",
                    "course_code": "",
                    "active": "true",
                },
                {
                    "institutional_id": "3234567",
                    "email": "manager.person@warwick.ac.uk",
                    "first_name": "Manager",
                    "last_name": "Person",
                    "role": "Manager",
                    "department_code": "ENGR",
                    "course_code": "",
                    "active": "true",
                },
            ]
        )

    assert load_warwick_people(app_db, path) == 2
    assert repositories.fetch_warwick_person(app_db, "2234567").role == "Staff"
    assert repositories.fetch_warwick_person(app_db, "3234567").role == "Manager"


def test_fr_reg_17_synthetic_directory_has_three_roles(tmp_path):
    path = generate_warwick_people_csv(tmp_path / "warwick_people.csv", count=100)

    with path.open(newline="", encoding="utf-8") as stream:
        roles = {row["role"] for row in csv.DictReader(stream)}

    assert roles == {"Student", "Staff", "Manager"}
