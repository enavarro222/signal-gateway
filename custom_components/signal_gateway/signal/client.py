"""Unified Signal client combining HTTP and WebSocket capabilities."""

from __future__ import annotations

from typing import Any, Callable, Optional

import aiohttp

from .http_client import SignalHTTPClient
from .websocket_listener import SignalWebSocketListener

_LOGGER = None  # Will be initialized if needed


class SignalClient:
    """Unified client for Signal-cli-rest-api with HTTP and WebSocket support."""

    def __init__(self, api_url: str, phone_number: str, session: aiohttp.ClientSession):
        """Initialize the Signal client.

        Args:
            api_url: Base URL of the Signal-cli-rest-api service
            phone_number: Phone number associated with this Signal account
            session: aiohttp ClientSession for HTTP requests
        """
        self._http_client = SignalHTTPClient(api_url, phone_number, session)
        self._ws_listener = SignalWebSocketListener(api_url, phone_number, session)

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
        return await self._http_client.send_message(
            target, message, base64_attachments, text_mode
        )

    @property
    def phone_number(self) -> str:
        """Phone number of the Signal account used by this client."""
        return self._http_client.phone_number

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
        """
        await self._http_client.send_reaction(
            recipient, emoji, target_author, target_timestamp, remove
        )

    async def delete_message(self, recipient: str, target_timestamp: int) -> None:
        """Delete for everyone a message this account sent.

        Args:
            recipient: Phone number or group ID ("group.…") of the conversation
            target_timestamp: Timestamp (ms) of the message to delete
        """
        await self._http_client.remote_delete(recipient, target_timestamp)

    def set_message_handler(self, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Set the callback handler for incoming WebSocket messages.

        Args:
            handler: Async callable that receives message dictionaries
        """
        self._ws_listener.set_message_handler(handler)

    async def start_listening(self) -> None:
        """Connect to the WebSocket and start listening for incoming messages."""
        await self._ws_listener.connect()

    async def stop_listening(self) -> None:
        """Disconnect from the WebSocket."""
        await self._ws_listener.disconnect()
