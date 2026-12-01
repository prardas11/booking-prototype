from conftest import STRONG_PASSWORD, emailed_code
from conftest import auth_page_app as _app
from conftest import widget_button as _button
from conftest import widget_input as _input


def test_new_manager_registers_then_verifies_with_code(app_db, outbox, disk_db):
    app = _app("registration_page", "RegistrationPage", disk_db()).run()

    _input(app, "Warwick university ID").set_value("3234567")
    _input(app, "Full name").set_value("Lee Manager")
    _input(app, "Warwick email").set_value("lee@example.org")
    _input(app, "Password").set_value(STRONG_PASSWORD)
    _button(app, "Create account").click().run()

    assert not app.exception
    assert [w.label for w in app.text_input] == ["Email code"]

    _input(app, "Email code").set_value(emailed_code(outbox[-1]))
    _button(app, "Verify code").click().run()

    assert "signed_in_user_id" in app.session_state


def test_existing_registry_id_is_refused(add_person, outbox, disk_db):
    add_person(institutional_id="1000009", email="taken@example.org")
    app = _app("registration_page", "RegistrationPage", disk_db()).run()

    _input(app, "Warwick university ID").set_value("1000009")
    _input(app, "Warwick email").set_value("brand.new@example.org")
    _input(app, "Password").set_value(STRONG_PASSWORD)
    _button(app, "Create account").click().run()

    assert any("already in the registry" in e.value for e in app.error)
    assert outbox == []
