"""Password hashing and session tokens (NFR-SEC-01)."""

import pytest

from app.core.security import (
    PASSWORD_MIN_LENGTH,
    PasswordPolicyError,
    burn_password_check,
    hash_password,
    hash_token,
    new_token,
    password_needs_rehash,
    verify_password,
)


def test_hash_is_argon2id_and_verifies() -> None:
    hashed = hash_password("correct horse 1")

    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "correct horse 1")
    assert not verify_password(hashed, "correct horse 2")
    assert not password_needs_rehash(hashed)


def test_same_password_gets_a_different_salt() -> None:
    assert hash_password("same-password-1") != hash_password("same-password-1")


@pytest.mark.parametrize("password", ["x" * (PASSWORD_MIN_LENGTH - 1), "x" * 129])
def test_password_length_is_enforced(password: str) -> None:
    with pytest.raises(PasswordPolicyError):
        hash_password(password)


def test_damaged_hash_never_verifies() -> None:
    assert not verify_password("not-a-hash", "whatever-password")
    assert password_needs_rehash("not-a-hash")


def test_burn_password_check_runs() -> None:
    burn_password_check("any-password-at-all")  # must not raise


def test_tokens_are_random_and_hashes_are_stable() -> None:
    first, second = new_token(), new_token()

    assert first != second
    assert len(first) == 43
    assert hash_token(first) == hash_token(first)
    assert hash_token(first) != hash_token(second)
    assert len(hash_token(first)) == 64
    assert first not in hash_token(first)
