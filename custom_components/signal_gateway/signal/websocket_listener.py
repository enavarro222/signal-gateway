"""WebSocket listener for Signal messages."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Callable, Dict, Optional

import aiohttp

from .envelope import is_reaction, is_reply, is_text_message

_LOGGER = logging.getLogger(__name__)


class SignalWebSocketListener:  # pylint: disable=too-many-instance-attributes
    """Listen for incoming Signal messages via WebSocket."""

    # Maximum number of consecutive failed connections before giving up; None
    # retries forever (the add-on may be down for minutes during an update).
    max_retries: Optional[int] = None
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
        self._task: Optional[asyncio.Task[None]] = None
        self._message_handler: Optional[Callable[[dict[str, Any]], Any]] = None
        self._running = False
        self._retry_count = 0  # consecutive failed connections
        self._connected_at: Optional[float] = None  # monotonic time of connection
        self._clock: Callable[[], float] = time.monotonic

    def set_message_handler(self, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Set the callback handler for incoming messages."""
        self._message_handler = handler

    async def connect(self) -> None:
        """Connect to the WebSocket and start listening."""
        if self._running:
            _LOGGER.warning("WebSocket listener is already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._listen())

    async def disconnect(self) -> None:
        """Disconnect from the WebSocket."""
        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.error("Error while disconnecting WebSocket: %s", err)
            finally:
                self._task = None

    async def _listen(self) -> None:
        """Listen for messages from the WebSocket, reconnecting when it drops."""
        ws_url = f"{self.api_url.replace('http', 'ws')}/v1/receive/{self.phone_number}"
        self._retry_count = 0

        try:
            while self._running:
                self._connected_at = None
                error: Optional[Exception] = None
                try:
                    await self._connect_and_listen(ws_url)
                except asyncio.CancelledError:
                    _LOGGER.info("WebSocket listener task cancelled")
                    raise
                except Exception as err:  # pylint: disable=broad-except
                    error = err
                if not self._running:
                    break
                if self._was_stable():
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
                # Log the first attempts, then once in a while only.
                verbose = self._retry_count <= 10 or self._retry_count % 10 == 0
                if error is not None:
                    (_LOGGER.warning if verbose else _LOGGER.debug)(
                        "Failed to connect to Signal WebSocket (attempt %d): %s. "
                        "Retrying in %d seconds...",
                        self._retry_count,
                        error,
                        self._next_delay(),
                    )
                else:
                    (_LOGGER.info if verbose else _LOGGER.debug)(
                        "Signal WebSocket closed, reconnecting in %d seconds",
                        self._next_delay(),
                    )
                if self._running:
                    try:
                        await asyncio.sleep(self._next_delay())
                    except asyncio.CancelledError:
                        _LOGGER.info(
                            "WebSocket listener task cancelled during retry delay"
                        )
                        raise
        finally:
            _LOGGER.info("WebSocket listener stopped")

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
        return min(self.retry_delay * 2 ** min(failures - 1, 16), self.max_retry_delay)

    async def _connect_and_listen(self, ws_url: str) -> None:
        """Connect to WebSocket and listen for messages."""
        # Use ws_close=None to avoid timeout on connection close
        timeout = aiohttp.ClientWSTimeout(ws_close=None)
        async with self.session.ws_connect(
            ws_url, timeout=timeout, heartbeat=self.heartbeat
        ) as websocket:
            _LOGGER.info("Connected to Signal WebSocket")
            self._connected_at = self._clock()
            try:
                async for msg in websocket:
                    if not self._running:
                        break
                    if not await self._process_ws_message(msg, websocket):
                        break
            except asyncio.CancelledError:
                _LOGGER.info("WebSocket listening task cancelled")
                raise
            except Exception as err:
                _LOGGER.error("Error processing WebSocket messages: %s", err)
                raise

    async def _process_ws_message(
        self, msg: aiohttp.WSMessage, websocket: aiohttp.ClientWebSocketResponse
    ) -> bool:
        """Process a single message from the WebSocket connection.

        Returns:
            bool: True to continue listening, False to stop.
        """
        if msg.type == aiohttp.WSMsgType.TEXT:
            await self._handle_message(msg.data)
            return True
        if msg.type == aiohttp.WSMsgType.ERROR:
            _LOGGER.error("WebSocket error: %s", websocket.exception())
            return False
        if msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
            _LOGGER.info("WebSocket connection closed")
            return False
        return True

    def is_received_msg(self, msg: Dict) -> bool:
        """Whether the envelope is passed on: a text message, a reaction or a reply."""
        return is_text_message(msg) or is_reaction(msg) or is_reply(msg)

    async def _handle_message(self, message: str) -> None:
        try:
            data = json.loads(message)
            _LOGGER.debug("Received WebSocket data: %s", data)
            if self._message_handler and self.is_received_msg(data):
                await self._message_handler(data)
        except json.JSONDecodeError as err:
            _LOGGER.error("Failed to parse WebSocket message: %s", err)
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.error("Error handling WebSocket message: %s", err)
