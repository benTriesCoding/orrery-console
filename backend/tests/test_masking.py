"""Contact masking (NFR-PRIV-02)."""

import pytest

from app.core.masking import mask_email, mask_phone, phone_last4


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("010-1234-5678", "010-****-5678"),
        ("01012345678", "010****5678"),
        ("+82 10-1234-5678", "+82 **-****-5678"),
        ("042-000-0000", "042-***-0000"),
        ("(555) 123-4567", "(555) ***-4567"),
        ("1234", "****"),
        (None, None),
    ],
)
def test_mask_phone(raw: str | None, masked: str | None) -> None:
    assert mask_phone(raw) == masked


def test_masked_phone_hides_middle_digits() -> None:
    masked = mask_phone("010-9876-5432")
    assert masked is not None
    assert "9876" not in masked
    assert masked.endswith("5432")


@pytest.mark.parametrize(
    ("raw", "last4"),
    [("010-1234-5678", "5678"), ("+82 10-1234-5678", "5678"), ("", None), (None, None)],
)
def test_phone_last4(raw: str | None, last4: str | None) -> None:
    assert phone_last4(raw) == last4


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("hong.gildong@example.com", "ho***@example.com"),
        ("ab@example.com", "a***@example.com"),
        ("a@example.com", "a***@example.com"),
        ("not-an-email", "***"),
        ("@example.com", "***"),
        (None, None),
    ],
)
def test_mask_email(raw: str | None, masked: str | None) -> None:
    assert mask_email(raw) == masked


def test_masked_email_does_not_reveal_name_length() -> None:
    short = mask_email("abc@example.com")
    long = mask_email("abcdefghijk@example.com")
    assert short is not None and long is not None
    assert len(short) == len(long)
