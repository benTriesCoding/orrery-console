"""Passwords and session tokens (NFR-SEC-01, FR-AUTH-03).

- Passwords are hashed with Argon2id (argon2-cffi's default settings, the
  RFC 9106 "low memory" profile). Each hash string carries its own random
  salt and settings, so it can be checked later without anything else.
- Session tokens are 256-bit random strings. The browser keeps the token in
  a cookie; the database keeps only an HMAC-SHA256 of it, keyed with
  SECRET_KEY, so a copy of the database cannot be used to log in.

Never log a password, a token or a hash.
"""

import hashlib
import hmac
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

PASSWORD_MIN_LENGTH = 10  # NFR-SEC-01
PASSWORD_MAX_LENGTH = 128  # caps the hashing work one request can cause

_hasher = PasswordHasher()  # type Argon2id by default


class PasswordPolicyError(ValueError):
    """The password is too short or too long."""


def check_password_policy(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise PasswordPolicyError(f"password must be at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise PasswordPolicyError(f"password must be at most {PASSWORD_MAX_LENGTH} characters")


def hash_password(password: str) -> str:
    """Return an Argon2id hash ("$argon2id$..."). Raises PasswordPolicyError."""
    check_password_policy(password)
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True if the password matches. A wrong password or a damaged hash gives False."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """True if the hash used older settings; the login code then stores a fresh hash."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    """Spend as long as a real check, for unknown usernames.

    Without this, a login for a username that does not exist would answer
    faster, revealing which usernames exist (FR-AUTH-01).
    """
    verify_password(_dummy_hash(), password)


def new_token() -> str:
    """A random URL-safe token (32 bytes = 256 bits; 43 characters)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """HMAC-SHA256 of a session token, as 64 hex characters (what the database stores)."""
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()
