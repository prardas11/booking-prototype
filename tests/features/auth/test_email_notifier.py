import config
from features.auth.email_notifier import ConsoleEmailNotifier, EmailNotifier, SmtpEmailNotifier
from models.sign_in import EmailMessage


def test_console_is_the_default_and_keeps_an_outbox(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    notifier = EmailNotifier.current()

    notifier.send(EmailMessage("a@example.org", "Hi", "Body"))

    assert isinstance(notifier, ConsoleEmailNotifier)
    assert notifier.outbox[-1].to == "a@example.org"


def test_smtp_is_used_when_configured(monkeypatch):
    sent = []

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            sent.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            sent.append(("starttls",))

        def login(self, user, password):
            sent.append(("login", user))

        def send_message(self, mime):
            sent.append(("send", mime["To"], mime["Subject"]))

    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(config, "SMTP_USERNAME", "mailer")
    monkeypatch.setattr("smtplib.SMTP", FakeSmtp)

    notifier = EmailNotifier.current()
    notifier.send(EmailMessage("a@example.org", "Code", "123456"))

    assert isinstance(notifier, SmtpEmailNotifier)
    assert sent == [
        ("connect", "smtp.example.org", config.SMTP_PORT),
        ("starttls",),
        ("login", "mailer"),
        ("send", "a@example.org", "Code"),
    ]


def test_override_wins_and_can_be_cleared():
    override = ConsoleEmailNotifier()
    EmailNotifier.use(override)
    try:
        assert EmailNotifier.current() is override
    finally:
        EmailNotifier.use(None)
    assert EmailNotifier.current() is not override


def _failing_smtp(error):
    class FailingSmtp:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            raise error

    return FailingSmtp


import smtplib  # noqa: E402

import pytest  # noqa: E402

from models.errors import EmailDeliveryError  # noqa: E402


@pytest.mark.parametrize(
    "error",
    [
        smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"),
        smtplib.SMTPServerDisconnected("Connection unexpectedly closed"),
        OSError("network unreachable"),
    ],
)
def test_smtp_failures_become_email_delivery_errors(monkeypatch, error):
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(config, "SMTP_USERNAME", "mailer")
    monkeypatch.setattr("smtplib.SMTP", _failing_smtp(error))

    with pytest.raises(EmailDeliveryError):
        SmtpEmailNotifier().send(EmailMessage("a@example.org", "Code", "123456"))
