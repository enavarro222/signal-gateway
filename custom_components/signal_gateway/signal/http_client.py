"""HTTP client for signal-cli-rest-api.

See https://github.com/bbernhard/signal-cli-rest-api
"""

from __future__ import annotations

import json
import logging
from typing import Any

import aiohttp

from .exceptions import SignalApiError, SignalConnectionError

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)


class SignalHTTPClient:
    """HTTP client for signal-cli-rest-api."""

    def __init__(
        self, api_url: str, phone_number: str, session: aiohttp.ClientSession
    ) -> None:
        """Initialize the HTTP client."""
        self.api_url = api_url.rstrip("/")
        self.phone_number = phone_number
        self.session = session

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        """Send a request and return the decoded JSON answer (None if empty).

        Raises:
            SignalConnectionError: If the API cannot be reached
            SignalApiError: If the API answers with an error status

        """
        try:
            async with self.session.request(
                method, f"{self.api_url}{path}", json=payload, timeout=TIMEOUT
            ) as response:
                text = await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SignalConnectionError(
                f"Error connecting to the Signal API: {err}"
            ) from err
        if response.status >= 300:
            raise SignalApiError(response.status, text)
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            _LOGGER.debug("Signal API answer is not JSON: %s", text)
            return {"response": text}

    async def get_about(self) -> dict[str, Any]:
        """Return the API description: version, mode (json-rpc, native…)."""
        about = await self._request("GET", "/v1/about")
        return about if isinstance(about, dict) else {}

    async def get_accounts(self) -> list[str]:
        """Return the phone numbers registered on the API.

        Older versions list the numbers, newer ones list objects with a
        ``number`` key.
        """
        accounts = await self._request("GET", "/v1/accounts") or []
        return [
            account["number"] if isinstance(account, dict) else str(account)
            for account in accounts
            if not isinstance(account, dict) or "number" in account
        ]

    async def send_message(
        self,
        target: str,
        message: str,
        base64_attachments: list[str] | None = None,
        text_mode: str = "normal",
    ) -> Any:
        """Send a message and return the API answer (it holds its timestamp)."""
        payload: dict[str, Any] = {
            "recipients": [target],
            "message": message,
            "number": self.phone_number,
            "text_mode": text_mode,
        }
        if base64_attachments:
            payload["base64_attachments"] = base64_attachments
        _LOGGER.debug(
            "Sending message to %s (message length: %d, attachments: %d)",
            target,
            len(message),
            len(base64_attachments or []),
        )
        return await self._request("POST", "/v2/send", payload)

    async def send_reaction(
        self,
        recipient: str,
        emoji: str,
        target_author: str,
        target_timestamp: int,
        remove: bool = False,
    ) -> None:
        """Add (or remove) an emoji reaction on an existing message.

        Args:
            recipient: Phone number or group ID ("group.…") of the conversation
            emoji: The reaction emoji
            target_author: Phone number or UUID of the author of the target message
            target_timestamp: Timestamp (ms) of the target message
            remove: Remove the reaction instead of adding it

        """
        payload = {
            "recipient": recipient,
            "reaction": emoji,
            "target_author": target_author,
            "timestamp": target_timestamp,
        }
        _LOGGER.debug(
            "%s reaction %s on message %s in %s",
            "Removing" if remove else "Sending",
            emoji,
            target_timestamp,
            recipient,
        )
        await self._request(
            "DELETE" if remove else "POST",
            f"/v1/reactions/{self.phone_number}",
            payload,
        )

    async def remote_delete(self, recipient: str, target_timestamp: int) -> None:
        """Delete for everyone a message this account sent.

        Args:
            recipient: Phone number or group ID ("group.…") of the conversation
            target_timestamp: Timestamp (ms) of the message to delete

        """
        _LOGGER.debug("Deleting message %s in %s", target_timestamp, recipient)
        await self._request(
            "DELETE",
            f"/v1/remote-delete/{self.phone_number}",
            {"recipient": recipient, "timestamp": target_timestamp},
        )
