"""Outgoing email for sign-in codes and links.

``ConsoleEmailNotifier`` is the default: it writes each email to the app log and keeps
an in-memory outbox, so development and tests need no mail server. Set ``SMTP_HOST``
(see ``config``) to send real email through ``SmtpEmailNotifier``.
"""

import logging
import smtplib
from email.message import EmailMessage as MimeMessage

import config
from models.errors import EmailDeliveryError
from models.sign_in import EmailMessage

_LOGGER = logging.getLogger("booking.email")


class EmailNotifier:
    """Base class. ``EmailNotifier.current()`` returns the one to use."""

    _override: "EmailNotifier | None" = None
    _console: "ConsoleEmailNotifier | None" = None

    def send(self, message: EmailMessage) -> None:
        raise NotImplementedError

    @classmethod
    def current(cls) -> "EmailNotifier":
        if cls._override is not None:
            return cls._override
        if config.SMTP_HOST:
            return SmtpEmailNotifier()
        if EmailNotifier._console is None:
            EmailNotifier._console = ConsoleEmailNotifier()
        return EmailNotifier._console

    @classmethod
    def use(cls, notifier: "EmailNotifier | None") -> None:
        """Replace the notifier (tests). ``None`` restores the configured one."""
        EmailNotifier._override = notifier


class ConsoleEmailNotifier(EmailNotifier):
    """Development notifier: log the email and remember it."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)
        _LOGGER.warning(
            "Email (not sent, SMTP_HOST is unset)\nTo: %s\nSubject: %s\n\n%s",
            message.to,
            message.subject,
            message.body,
        )


class SmtpEmailNotifier(EmailNotifier):
    def send(self, message: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"] = config.SMTP_FROM
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.body)
        try:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as client:
                client.starttls()
                if config.SMTP_USERNAME:
                    client.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
                client.send_message(mime)
        except smtplib.SMTPAuthenticationError as error:
            _LOGGER.error(
                "SMTP login refused by %s (%s). Check SMTP_USERNAME and SMTP_PASSWORD "
                "(for Gmail, a 16-character App Password without spaces).",
                config.SMTP_HOST,
                error.smtp_code,
            )
            raise EmailDeliveryError("smtp-auth") from error
        except smtplib.SMTPServerDisconnected as error:
            _LOGGER.error(
                "SMTP server %s closed the connection, usually because the username or "
                "password was refused (Gmail does this for a bad App Password).",
                config.SMTP_HOST,
            )
            raise EmailDeliveryError("smtp-disconnected") from error
        except (smtplib.SMTPException, OSError) as error:
            _LOGGER.error(
                "Could not send email through %s:%s: %s: %s",
                config.SMTP_HOST,
                config.SMTP_PORT,
                type(error).__name__,
                error,
            )
            raise EmailDeliveryError("smtp-error") from error
