"""Helpers on recipients."""

from __future__ import annotations


def parse_recipients(recipients: str) -> list[str]:
    r"""Parse recipients separated by newlines and/or commas.

    Examples:
        >>> parse_recipients("+1234567890")
        ['+1234567890']
        >>> parse_recipients("+1234567890, +9876543210")
        ['+1234567890', '+9876543210']
        >>> parse_recipients("+1234567890\n+9876543210, +5551234567")
        ['+1234567890', '+9876543210', '+5551234567']
        >>> parse_recipients("  +1234567890  ,  +9876543210  ")
        ['+1234567890', '+9876543210']
        >>> parse_recipients("")
        []
        >>> parse_recipients("  \n  \n  ")
        []

    """
    return [
        recipient.strip()
        for line in recipients.splitlines()
        for recipient in line.split(",")
        if recipient.strip()
    ]


def normalize_target(target: str | int) -> str:
    """Restore the '+' of a phone number Home Assistant turned into digits.

    Templates render "+33612345678" as the number 33612345678, losing its "+".
    Group ids and usernames are kept as they are.

    Examples:
        >>> normalize_target("+1234567890")
        '+1234567890'
        >>> normalize_target("1234567890")
        '+1234567890'
        >>> normalize_target(1234567890)
        '+1234567890'
        >>> normalize_target(" group.abc ")
        'group.abc'

    """
    target = str(target).strip()
    if target.isdigit():
        return f"+{target}"
    return target
