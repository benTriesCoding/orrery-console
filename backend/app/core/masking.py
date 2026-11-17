"""Contact masking (requirements 5.1, NFR-PRIV-02).

Phone numbers and emails are stored in full but shown masked in lists and
exports unless the caller has pii.reveal:
    010-1234-5678         -> 010-****-5678
    01012345678           -> 010****5678
    +82 10-1234-5678      -> +82 **-****-5678
    (555) 123-4567        -> (555) ***-4567
    hong.gildong@example.com  -> ho***@example.com
The masked form never reveals the length of the hidden part of an email.
"""

import re

_SEPARATORS = re.compile(r"[\s\-().]")
KEEP_LAST_DIGITS = 4
KEEP_FIRST_DIGITS = 3  # used when the number has no separators


def mask_phone(value: str | None) -> str | None:
    """Keep the first group (or first 3 digits) and the last 4 digits; mask the rest."""
    if value is None:
        return None
    digit_positions = [i for i, char in enumerate(value) if char.isdigit()]
    if len(digit_positions) <= KEEP_LAST_DIGITS:
        return "".join("*" if char.isdigit() else char for char in value)

    keep = set(digit_positions[-KEEP_LAST_DIGITS:])
    # The first group: the digits before the first separator that follows a digit.
    first_separator = _SEPARATORS.search(value, digit_positions[0])
    if first_separator is not None:
        keep.update(i for i in digit_positions if i < first_separator.start())
    elif len(digit_positions) > KEEP_FIRST_DIGITS + KEEP_LAST_DIGITS:
        keep.update(digit_positions[:KEEP_FIRST_DIGITS])
    return "".join(
        "*" if char.isdigit() and index not in keep else char for index, char in enumerate(value)
    )


def phone_last4(value: str | None) -> str | None:
    """The last 4 digits, e.g. for the "phone last 4" column (FR-CS-01)."""
    if value is None:
        return None
    digits = [char for char in value if char.isdigit()]
    return "".join(digits[-KEEP_LAST_DIGITS:]) if digits else None


def mask_email(value: str | None) -> str | None:
    """Keep the first 2 characters of the name (1 if it is short) and the domain."""
    if value is None:
        return None
    name, at, domain = value.partition("@")
    if not at or not name or not domain:
        return "***"
    visible = name[:2] if len(name) > 2 else name[:1]
    return f"{visible}***@{domain}"
