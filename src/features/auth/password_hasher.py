"""scrypt password hashing and constant-time verification."""

import base64
import hashlib
import hmac
import secrets

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LENGTH = 64
_SALT_LENGTH = 16
_DUMMY_SALT = b"\x00" * _SALT_LENGTH


class PasswordHasher:
    @staticmethod
    def _digest(password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=_SCRYPT_LENGTH,
        )

    @staticmethod
    def _encode(salt: bytes, digest: bytes) -> str:
        return (
            f"scrypt$n={_SCRYPT_N},r={_SCRYPT_R},p={_SCRYPT_P}$"
            f"{base64.b64encode(salt).decode('ascii')}$"
            f"{base64.b64encode(digest).decode('ascii')}"
        )

    @staticmethod
    def hash(password: str) -> str:
        salt = secrets.token_bytes(_SALT_LENGTH)
        return PasswordHasher._encode(salt, PasswordHasher._digest(password, salt))

    @staticmethod
    def verify(password: str, encoded_hash: str | None) -> bool:
        if not encoded_hash:
            return False
        try:
            algorithm, parameters, salt_text, digest_text = encoded_hash.split("$")
            if algorithm != "scrypt" or parameters != "n=16384,r=8,p=1":
                return False
            salt = base64.b64decode(salt_text, validate=True)
            expected = base64.b64decode(digest_text, validate=True)
            if len(salt) != _SALT_LENGTH or len(expected) != _SCRYPT_LENGTH:
                return False
            actual = PasswordHasher._digest(password, salt)
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(actual, expected)

    @staticmethod
    def dummy_hash() -> str:
        """A fixed hash used to keep timing equal when no account exists."""
        return PasswordHasher._encode(
            _DUMMY_SALT, PasswordHasher._digest("invalid student password", _DUMMY_SALT)
        )
