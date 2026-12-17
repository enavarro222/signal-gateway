"""WebSocket listener for Signal messages."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
import logging
import time
from typing import Any

import aiohttp

from .envelope import is_reaction, is_reply, is_text_message

_LOGGER = logging.getLogger(__name__)

MessageHandler = Callable[[dict[str, Any]], Awaitable[None]]
StateHandler = Callable[[bool], None]


class SignalWebSocketListener:
    """Listen for incoming Signal messages via WebSocket.

    The listener reconnects forever with a bounded backoff. A lost connection
    is logged once as a warning, and once more when it comes back.
    """

    # Maximum number of consecutive failed connections before giving up; None
    # retries forever (the add-on may be down for minutes during an update).
    max_retries: int | None = None
    retry_delay: float = 5  # First delay (s) between attempts, doubled each time
    max_retry_delay: float = 60  # Upper bound of the delay between attempts
    # Ping period (s): a half-open connection (signal-cli-rest-api restarted
    # without closing it) is detected and reopened instead of staying silent.
    heartbeat: float = 20
    # A connection that stays up at least this long (s) counts as a success and
    # resets the backoff; one closed sooner counts as a failed attempt.
    stable_after: float = 30

    def __init__(
        self, api_url: str, phone_number: str, session: aiohttp.ClientSession
    ) -> None:
        """Initialize the WebSocket listener."""
        self.api_url = api_url.rstrip("/")
        self.phone_number = phone_number
        self.session = session
        self._task: asyncio.Task[None] | None = None
        self._message_handler: MessageHandler | None = None
        self._state_handler: StateHandler | None = None
        self._running = False
        self._retry_count = 0  # consecutive failed connections
        self._connected_at: float | None = None  # monotonic time of connection
        self._outage_logged = False
        self._clock: Callable[[], float] = time.monotonic

    @property
    def connected(self) -> bool:
        """Whether the WebSocket is open."""
        return self._connected_at is not None

    @property
    def retry_count(self) -> int:
        """Number of consecutive failed connections."""
        return self._retry_count

    def set_message_handler(self, handler: MessageHandler) -> None:
        """Set the callback handler for incoming messages."""
        self._message_handler = handler

    def set_state_handler(self, handler: StateHandler | None) -> None:
        """Set the callback told when the connection opens (True) or drops."""
        self._state_handler = handler

    async def connect(self) -> None:
        """Start listening in a background task."""
        if self._running:
            _LOGGER.warning("WebSocket listener is already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._listen())

    async def disconnect(self) -> None:
        """Stop listening."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:
                _LOGGER.exception("Error while disconnecting WebSocket")
            finally:
                self._task = None
        self._set_connected(None)

    def _set_connected(self, connected_at: float | None) -> None:
        was_connected = self.connected
        self._connected_at = connected_at
        if was_connected != self.connected and self._state_handler is not None:
            self._state_handler(self.connected)

    async def _listen(self) -> None:
        """Listen for messages from the WebSocket, reconnecting when it drops."""
        ws_url = (
            f"{self.api_url.replace('http', 'ws', 1)}/v1/receive/{self.phone_number}"
        )
        self._retry_count = 0
        try:
            while self._running:
                error: Exception | None = None
                try:
                    await self._connect_and_listen(ws_url)
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - any failure is retried
                    error = err
                stable = self._was_stable()
                self._set_connected(None)
                if not self._running:
                    break
                if stable:
                    self._retry_count = 0
                self._retry_count += 1
                if (
                    self.max_retries is not None
                    and self._retry_count > self.max_retries
                ):
                    _LOGGER.error(
                        "Failed to connect to Signal WebSocket after %d retries: %s",
                        self.max_retries,
                        error or "connection closed right after opening",
                    )
                    self._running = False
                    break
                self._log_outage(error)
                await asyncio.sleep(self._next_delay())
        finally:
            self._set_connected(None)
            _LOGGER.debug("WebSocket listener stopped")

    def _log_outage(self, error: Exception | None) -> None:
        """Log a lost connection once; further attempts only in debug."""
        reason = error or "connection closed"
        if self._retry_count == 1 and error is None:
            # A clean close: usually signal-cli-rest-api restarting.
            _LOGGER.debug("Signal WebSocket closed, reconnecting")
            return
        if not self._outage_logged:
            _LOGGER.warning(
                "Signal WebSocket unavailable (%s), retrying in the background",
                reason,
            )
            self._outage_logged = True
        else:
            _LOGGER.debug(
                "Signal WebSocket attempt %d failed: %s", self._retry_count, reason
            )

    def _was_stable(self) -> bool:
        """Whether the last connection opened and stayed up long enough."""
        return (
            self._connected_at is not None
            and self._clock() - self._connected_at >= self.stable_after
        )

    def _next_delay(self) -> float:
        """Delay before the next attempt: doubles with each failure, bounded."""
        failures = max(self._retry_count, 1)
        # Bounded exponent: no float overflow however long the outage lasts.
        return float(
            min(self.retry_delay * 2 ** min(failures - 1, 16), self.max_retry_delay)
        )

    async def _connect_and_listen(self, ws_url: str) -> None:
        """Connect to the WebSocket and listen for messages."""
        # ws_close=None: no timeout on connection close
        timeout = aiohttp.ClientWSTimeout(ws_close=None)
        async with self.session.ws_connect(
            ws_url, timeout=timeout, heartbeat=self.heartbeat
        ) as websocket:
            if self._outage_logged:
                _LOGGER.info("Signal WebSocket is available again")
                self._outage_logged = False
            else:
                _LOGGER.debug("Connected to Signal WebSocket")
            self._set_connected(self._clock())
            async for msg in websocket:
                if not self._running or not await self._process_ws_message(
                    msg, websocket
                ):
                    break

    async def _process_ws_message(
        self, msg: aiohttp.WSMessage, websocket: aiohttp.ClientWebSocketResponse
    ) -> bool:
        """Process a single message from the WebSocket connection.

        Returns:
            True to continue listening, False to stop.

        """
        if msg.type == aiohttp.WSMsgType.TEXT:
            await self._handle_message(msg.data)
            return True
        if msg.type == aiohttp.WSMsgType.ERROR:
            _LOGGER.debug("WebSocket error: %s", websocket.exception())
            return False
        return msg.type not in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING)

    @staticmethod
    def is_received_msg(msg: dict[str, Any]) -> bool:
        """Whether the envelope is passed on: a text message, a reaction or a reply."""
        return is_text_message(msg) or is_reaction(msg) or is_reply(msg)

    async def _handle_message(self, message: str) -> None:
        try:
            data = json.loads(message)
        except json.JSONDecodeError as err:
            _LOGGER.warning("Failed to parse WebSocket message: %s", err)
            return
        _LOGGER.debug("Received WebSocket data: %s", data)
        if self._message_handler is None or not isinstance(data, dict):
            return
        if not self.is_received_msg(data):
            return
        try:
            await self._message_handler(data)
        except Exception:
            _LOGGER.exception("Error handling a Signal message")
