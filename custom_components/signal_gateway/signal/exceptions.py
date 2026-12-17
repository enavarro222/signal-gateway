"""Errors of the signal-cli-rest-api client."""

from __future__ import annotations


class SignalError(Exception):
    """Base error of the Signal client."""


class SignalConnectionError(SignalError):
    """The API could not be reached (network error or timeout)."""


class SignalApiError(SignalError):
    """The API answered with an error status."""

    def __init__(self, status: int, text: str) -> None:
        """Keep the HTTP status and the body of the answer."""
        super().__init__(f"Signal API error: {status} - {text}")
        self.status = status
        self.text = text
