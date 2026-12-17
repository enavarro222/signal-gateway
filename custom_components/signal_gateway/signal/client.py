"""Unified Signal client combining HTTP and WebSocket capabilities."""

from __future__ import annotations

from typing import Any

import aiohttp

from .http_client import SignalHTTPClient
from .websocket_listener import MessageHandler, SignalWebSocketListener, StateHandler


class SignalClient:
    """Client of one signal-cli-rest-api account, over HTTP and WebSocket.

    Every method raises ``SignalConnectionError`` when the API cannot be
    reached and ``SignalApiError`` when it answers with an error status.
    """

    def __init__(
        self, api_url: str, phone_number: str, session: aiohttp.ClientSession
    ) -> None:
        """Initialize the Signal client.

        Args:
            api_url: Base URL of the signal-cli-rest-api service
            phone_number: Phone number of the Signal account
            session: aiohttp session for HTTP and WebSocket requests

        """
        self._http_client = SignalHTTPClient(api_url, phone_number, session)
        self._ws_listener = SignalWebSocketListener(api_url, phone_number, session)

    @property
    def phone_number(self) -> str:
        """Phone number of the Signal account used by this client."""
        return self._http_client.phone_number

    @property
    def api_url(self) -> str:
        """Base URL of the API."""
        return self._http_client.api_url

    @property
    def listening(self) -> bool:
        """Whether the WebSocket listener is connected."""
        return self._ws_listener.connected

    @property
    def listener_retry_count(self) -> int:
        """Consecutive failed WebSocket connections."""
        return self._ws_listener.retry_count

    async def get_about(self) -> dict[str, Any]:
        """Return the API description (version, mode)."""
        return await self._http_client.get_about()

    async def get_accounts(self) -> list[str]:
        """Return the phone numbers registered on the API."""
        return await self._http_client.get_accounts()

    async def send_message(
        self,
        target: str,
        message: str,
        base64_attachments: list[str] | None = None,
        text_mode: str = "normal",
    ) -> Any:
        """Send a message; the answer holds its Signal timestamp.

        Args:
            target: Phone number or group ID to send to
            message: Message text to send
            base64_attachments: Optional list of base64 encoded attachments
            text_mode: Text formatting mode ("normal" or "styled")

        """
        return await self._http_client.send_message(
            target, message, base64_attachments, text_mode
        )

    async def send_reaction(
        self,
        recipient: str,
        emoji: str,
        target_author: str,
        target_timestamp: int,
        remove: bool = False,
    ) -> None:
        """Add (or remove) an emoji reaction on an existing message."""
        await self._http_client.send_reaction(
            recipient, emoji, target_author, target_timestamp, remove
        )

    async def delete_message(self, recipient: str, target_timestamp: int) -> None:
        """Delete for everyone a message this account sent."""
        await self._http_client.remote_delete(recipient, target_timestamp)

    def set_message_handler(self, handler: MessageHandler) -> None:
        """Set the callback for incoming messages."""
        self._ws_listener.set_message_handler(handler)

    def set_state_handler(self, handler: StateHandler | None) -> None:
        """Set the callback told when the WebSocket connects or drops."""
        self._ws_listener.set_state_handler(handler)

    async def start_listening(self) -> None:
        """Start receiving messages over the WebSocket (in the background)."""
        await self._ws_listener.connect()

    async def stop_listening(self) -> None:
        """Stop receiving messages."""
        await self._ws_listener.disconnect()
