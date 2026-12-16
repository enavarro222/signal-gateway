"""HTTP client for Signal-cli-rest-api."""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

import aiohttp

_LOGGER = logging.getLogger(__name__)


class SignalHTTPClient:  # pylint: disable=too-few-public-methods
    """HTTP client for Signal-cli-rest-api.

    See https://github.com/bbernhard/signal-cli-rest-api
    """

    def __init__(self, api_url: str, phone_number: str, session: aiohttp.ClientSession):
        """Initialize the HTTP client."""
        self.api_url = api_url.rstrip("/")
        self.phone_number = phone_number
        self.session = session

    async def send_message(
        self,
        target: str,
        message: str,
        base64_attachments: Optional[list[str]] = None,
        text_mode: str = "normal",
    ) -> dict[str, Any]:
        """Send a message via Signal.

        Args:
            target: Phone number or group ID to send to
            message: Message text to send
            base64_attachments: Optional list of base64 encoded attachments
            text_mode: Text formatting mode ("normal" or "styled", default: "normal")

        Returns:
            Response from the API
        """
        payload = {
            "recipients": [
                target,
            ],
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
            len(base64_attachments) if base64_attachments else 0,
        )

        try:
            async with self.session.post(
                f"{self.api_url}/v2/send",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response_text = await response.text()

                if response.status >= 300:
                    _LOGGER.error(
                        "Signal API error: %s - %s",
                        response.status,
                        response_text,
                    )
                    _LOGGER.debug(
                        "Failed request payload: recipients=%s, message_len=%d, attachments=%d",
                        payload["recipients"],
                        len(payload["message"]),
                        len(payload.get("base64_attachments", [])),
                    )
                    raise RuntimeError(
                        f"Signal API error: {response.status} - {response_text}"
                    )

                try:
                    return await response.json()
                except (aiohttp.ContentTypeError, json.JSONDecodeError):
                    # If JSON parsing fails, return the text
                    _LOGGER.warning("Response is not valid JSON: %s", response_text)
                    return {"success": True, "response": response_text}
        except aiohttp.ClientError as err:
            _LOGGER.error("Error connecting to Signal API: %s", err)
            raise

    async def send_reaction(  # pylint: disable=too-many-arguments,too-many-positional-arguments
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

        Raises:
            RuntimeError: If the API answers with an error status
            aiohttp.ClientError: If the API cannot be reached
        """
        payload = {
            "recipient": recipient,
            "reaction": emoji,
            "target_author": target_author,
            "timestamp": target_timestamp,
        }
        request = self.session.delete if remove else self.session.post

        _LOGGER.debug(
            "%s reaction %s on message %s in %s",
            "Removing" if remove else "Sending",
            emoji,
            target_timestamp,
            recipient,
        )

        try:
            async with request(
                f"{self.api_url}/v1/reactions/{self.phone_number}",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status >= 300:
                    response_text = await response.text()
                    _LOGGER.error(
                        "Signal API error: %s - %s", response.status, response_text
                    )
                    raise RuntimeError(
                        f"Signal API error: {response.status} - {response_text}"
                    )
        except aiohttp.ClientError as err:
            _LOGGER.error("Error connecting to Signal API: %s", err)
            raise

    async def remote_delete(self, recipient: str, target_timestamp: int) -> None:
        """Delete for everyone a message this account sent.

        Args:
            recipient: Phone number or group ID ("group.…") of the conversation
            target_timestamp: Timestamp (ms) of the message to delete

        Raises:
            RuntimeError: If the API answers with an error status
            aiohttp.ClientError: If the API cannot be reached
        """
        payload = {"recipient": recipient, "timestamp": target_timestamp}
        _LOGGER.debug("Deleting message %s in %s", target_timestamp, recipient)

        try:
            async with self.session.delete(
                f"{self.api_url}/v1/remote-delete/{self.phone_number}",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status >= 300:
                    response_text = await response.text()
                    _LOGGER.error(
                        "Signal API error: %s - %s", response.status, response_text
                    )
                    raise RuntimeError(
                        f"Signal API error: {response.status} - {response_text}"
                    )
        except aiohttp.ClientError as err:
            _LOGGER.error("Error connecting to Signal API: %s", err)
            raise
